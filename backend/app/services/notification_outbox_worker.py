import secrets

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.models.notification_outbox import NotificationOutbox


DEFAULT_LEASE_SECONDS = 120
DEFAULT_RETRY_DELAY_SECONDS = 30
MAX_RETRY_DELAY_SECONDS = 3600


def utc_now() -> datetime:
    """Return naive UTC time compatible with SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def generate_lease_token() -> str:
    """Generate a cryptographically random ownership token."""
    return secrets.token_hex(32)


def _valid_lease_token(lease_token: str | None) -> bool:
    return (
        isinstance(lease_token, str)
        and len(lease_token) == 64
        and bool(lease_token.strip())
    )


def claim_next_job(
    db: Session,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> NotificationOutbox | None:
    """Atomically claim one eligible job and assign a new ownership token."""

    if db.get_bind().dialect.name != "sqlite":
        raise RuntimeError(
            "The outbox worker currently requires SQLite."
        )

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive.")

    now = utc_now()
    lease_expiry = now + timedelta(seconds=lease_seconds)
    lease_token = generate_lease_token()

    eligible_time = or_(
        NotificationOutbox.next_attempt_at.is_(None),
        NotificationOutbox.next_attempt_at <= now,
    )

    retryable_status = and_(
        NotificationOutbox.status.in_(["PENDING", "RETRY"]),
        eligible_time,
        NotificationOutbox.attempt_count
        < NotificationOutbox.max_attempts,
    )

    expired_lease = and_(
        NotificationOutbox.status == "PROCESSING",
        NotificationOutbox.lease_expires_at <= now,
        NotificationOutbox.attempt_count
        < NotificationOutbox.max_attempts,
    )

    eligible = or_(retryable_status, expired_lease)

    exhausted = or_(
        and_(
            NotificationOutbox.status.in_(["PENDING", "RETRY"]),
            eligible_time,
            NotificationOutbox.attempt_count
            >= NotificationOutbox.max_attempts,
        ),
        and_(
            NotificationOutbox.status == "PROCESSING",
            NotificationOutbox.lease_expires_at <= now,
            NotificationOutbox.attempt_count
            >= NotificationOutbox.max_attempts,
        ),
    )

    try:
        db.execute(
            update(NotificationOutbox)
            .where(exhausted)
            .values(
                status="FAILED",
                lease_expires_at=None,
                lease_token=None,
                next_attempt_at=None,
                last_error=(
                    "Maximum attempts exhausted or final worker "
                    "lease expired."
                ),
                updated_at=now,
            )
        )

        candidate_id = (
            select(NotificationOutbox.id)
            .where(eligible)
            .order_by(
                NotificationOutbox.created_at.asc(),
                NotificationOutbox.id.asc(),
            )
            .limit(1)
            .scalar_subquery()
        )

        statement = (
            update(NotificationOutbox)
            .where(
                NotificationOutbox.id == candidate_id,
                eligible,
            )
            .values(
                status="PROCESSING",
                attempt_count=(
                    NotificationOutbox.attempt_count + 1
                ),
                lease_expires_at=lease_expiry,
                lease_token=lease_token,
                updated_at=now,
            )
            .returning(NotificationOutbox.id)
        )

        job_id = db.execute(statement).scalar_one_or_none()
        db.commit()

        if job_id is None:
            return None

        return db.get(NotificationOutbox, job_id)

    except Exception:
        db.rollback()
        raise


def extend_job_lease(
    db: Session,
    job_id: int,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    lease_token: str | None = None,
) -> bool:
    """Extend only an active lease owned by the caller."""

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive.")

    if not _valid_lease_token(lease_token):
        return False

    now = utc_now()

    try:
        result = db.execute(
            update(NotificationOutbox)
            .where(
                NotificationOutbox.id == job_id,
                NotificationOutbox.status == "PROCESSING",
                NotificationOutbox.lease_token == lease_token,
                NotificationOutbox.lease_expires_at > now,
            )
            .values(
                lease_expires_at=(
                    now + timedelta(seconds=lease_seconds)
                ),
                updated_at=now,
            )
        )

        db.commit()

        return result.rowcount == 1

    except Exception:
        db.rollback()
        raise


def mark_job_sent(
    db: Session,
    job_id: int,
    provider: str,
    provider_message_id: str | None = None,
    lease_token: str | None = None,
) -> bool:
    """
    Mark a job as accepted by the provider.

    The current lease owner must supply the matching token and
    the lease must still be active.

    SENT does not mean recipient delivery is confirmed.
    """

    if not provider or not provider.strip():
        raise ValueError("Provider name cannot be empty.")

    if not _valid_lease_token(lease_token):
        return False

    now = utc_now()

    try:
        result = db.execute(
            update(NotificationOutbox)
            .where(
                NotificationOutbox.id == job_id,
                NotificationOutbox.status == "PROCESSING",
                NotificationOutbox.lease_token == lease_token,
                NotificationOutbox.lease_expires_at > now,
            )
            .values(
                status="SENT",
                provider=provider.strip(),
                provider_message_id=provider_message_id,
                lease_expires_at=None,
                lease_token=None,
                next_attempt_at=None,
                last_error=None,
                updated_at=now,
            )
        )

        db.commit()

        return result.rowcount == 1

    except Exception:
        db.rollback()
        raise


def mark_job_delivered(
    db: Session,
    job_id: int,
    provider_message_id: str | None = None,
) -> bool:
    """
    Record a provider delivery confirmation.

    Only SENT jobs can transition to DELIVERED.
    """

    values = {
        "status": "DELIVERED",
        "updated_at": utc_now(),
    }

    if provider_message_id is not None:
        values["provider_message_id"] = provider_message_id

    try:
        result = db.execute(
            update(NotificationOutbox)
            .where(
                NotificationOutbox.id == job_id,
                NotificationOutbox.status == "SENT",
            )
            .values(**values)
        )

        db.commit()

        return result.rowcount == 1

    except Exception:
        db.rollback()
        raise


def schedule_job_retry(
    db: Session,
    job_id: int,
    error_message: str,
    base_delay_seconds: int = DEFAULT_RETRY_DELAY_SECONDS,
    max_delay_seconds: int = MAX_RETRY_DELAY_SECONDS,
    lease_token: str | None = None,
) -> bool:
    """
    Schedule exponential-backoff retry only for the current,
    active lease owner.
    """

    if base_delay_seconds <= 0:
        raise ValueError("base_delay_seconds must be positive.")

    if max_delay_seconds <= 0:
        raise ValueError("max_delay_seconds must be positive.")

    if not _valid_lease_token(lease_token):
        return False

    now = utc_now()

    try:
        job = (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.id == job_id,
                NotificationOutbox.status == "PROCESSING",
                NotificationOutbox.lease_token == lease_token,
                NotificationOutbox.lease_expires_at > now,
            )
            .first()
        )

        if job is None:
            return False

        error = str(error_message)[:4000]

        if job.attempt_count >= job.max_attempts:
            values = {
                "status": "FAILED",
                "lease_expires_at": None,
                "lease_token": None,
                "next_attempt_at": None,
                "last_error": error,
                "updated_at": now,
            }
        else:
            delay = min(
                base_delay_seconds * (2 ** (job.attempt_count - 1)),
                max_delay_seconds,
            )

            values = {
                "status": "RETRY",
                "lease_expires_at": None,
                "lease_token": None,
                "next_attempt_at": now + timedelta(seconds=delay),
                "last_error": error,
                "updated_at": now,
            }

        result = db.execute(
            update(NotificationOutbox)
            .where(
                NotificationOutbox.id == job_id,
                NotificationOutbox.status == "PROCESSING",
                NotificationOutbox.lease_token == lease_token,
                NotificationOutbox.lease_expires_at > now,
            )
            .values(**values)
        )

        db.commit()

        return result.rowcount == 1

    except Exception:
        db.rollback()
        raise


def mark_job_failed(
    db: Session,
    job_id: int,
    error_message: str,
    lease_token: str | None = None,
) -> bool:
    """Permanently fail a job only for its current active lease owner."""

    if not _valid_lease_token(lease_token):
        return False

    now = utc_now()

    try:
        result = db.execute(
            update(NotificationOutbox)
            .where(
                NotificationOutbox.id == job_id,
                NotificationOutbox.status == "PROCESSING",
                NotificationOutbox.lease_token == lease_token,
                NotificationOutbox.lease_expires_at > now,
            )
            .values(
                status="FAILED",
                lease_expires_at=None,
                lease_token=None,
                next_attempt_at=None,
                last_error=str(error_message)[:4000],
                updated_at=now,
            )
        )

        db.commit()

        return result.rowcount == 1

    except Exception:
        db.rollback()
        raise
