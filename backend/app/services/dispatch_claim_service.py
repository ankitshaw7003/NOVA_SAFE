import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.emergency_dispatch_claim import EmergencyDispatchClaim
from app.models.emergency_event import EmergencyEventRecord


def utc_now() -> datetime:
    """Return a naive UTC datetime compatible with SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_recipient_key(
    recipient_type: str,
    recipient_phone: str | None,
    recipient_name: str | None = None,
) -> str:
    """Create a stable, non-reversible recipient identifier."""
    normalized_type = recipient_type.strip().lower()

    if not normalized_type:
        raise ValueError("Recipient type cannot be empty.")

    if recipient_phone and recipient_phone.strip():
        identity = recipient_phone.strip()
    elif recipient_name and recipient_name.strip():
        identity = recipient_name.strip().lower()
    else:
        raise ValueError(
            "A recipient phone number or name is required."
        )

    raw_identity = f"{normalized_type}:{identity}"

    return hashlib.sha256(
        raw_identity.encode("utf-8")
    ).hexdigest()


def claim_dispatch(
    db: Session,
    emergency_event_id: int,
    recipient_key: str,
    channel: str,
    lease_seconds: int = 120,
) -> EmergencyDispatchClaim | None:
    """
    Atomically reserve a notification attempt.

    Returns a claim when acquired.
    Returns None when another worker owns it or it is completed.

    FAILED claims and expired IN_PROGRESS claims can be reclaimed.
    This implementation uses SQLite's atomic conflict handling.
    """

    if not recipient_key or len(recipient_key) != 64:
        raise ValueError(
            "recipient_key must be a 64-character SHA-256 hash."
        )

    if not channel or len(channel) > 30:
        raise ValueError("Invalid notification channel.")

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive.")

    if db.get_bind().dialect.name != "sqlite":
        raise RuntimeError(
            "Atomic dispatch claims currently require SQLite."
        )

    event = db.get(
        EmergencyEventRecord,
        emergency_event_id,
    )

    if event is None:
        raise ValueError(
            f"Emergency event {emergency_event_id} does not exist."
        )

    # End the read transaction before acquiring the write claim.
    db.commit()

    now = utc_now()
    lease_expiry = now + timedelta(seconds=lease_seconds)

    identity = {
        "emergency_event_id": emergency_event_id,
        "recipient_key": recipient_key,
        "channel": channel,
    }

    insert_statement = (
        sqlite_insert(EmergencyDispatchClaim)
        .values(
            **identity,
            status="IN_PROGRESS",
            attempt_number=1,
            lease_expires_at=lease_expiry,
            last_error=None,
        )
        .on_conflict_do_nothing(
            index_elements=[
                EmergencyDispatchClaim.emergency_event_id,
                EmergencyDispatchClaim.recipient_key,
                EmergencyDispatchClaim.channel,
            ]
        )
    )

    try:
        insert_result = db.execute(insert_statement)

        if insert_result.rowcount == 1:
            db.commit()

            return (
                db.query(EmergencyDispatchClaim)
                .filter_by(**identity)
                .one()
            )

        # The identity already exists. Only FAILED or expired claims
        # can be acquired again.
        reclaimable = or_(
            EmergencyDispatchClaim.status == "FAILED",
            and_(
                EmergencyDispatchClaim.status == "IN_PROGRESS",
                or_(
                    EmergencyDispatchClaim.lease_expires_at.is_(None),
                    EmergencyDispatchClaim.lease_expires_at <= now,
                ),
            ),
        )

        update_result = db.execute(
            update(EmergencyDispatchClaim)
            .where(
                EmergencyDispatchClaim.emergency_event_id
                == emergency_event_id,
                EmergencyDispatchClaim.recipient_key
                == recipient_key,
                EmergencyDispatchClaim.channel == channel,
                reclaimable,
            )
            .values(
                status="IN_PROGRESS",
                attempt_number=(
                    EmergencyDispatchClaim.attempt_number + 1
                ),
                lease_expires_at=lease_expiry,
                last_error=None,
                updated_at=now,
            )
        )

        db.commit()

        if update_result.rowcount != 1:
            return None

        return (
            db.query(EmergencyDispatchClaim)
            .filter_by(**identity)
            .one()
        )

    except Exception:
        db.rollback()
        raise


def complete_dispatch_claim(
    db: Session,
    claim_id: int,
) -> bool:
    """Mark a processed and persisted dispatch attempt as completed."""

    result = db.execute(
        update(EmergencyDispatchClaim)
        .where(
            EmergencyDispatchClaim.id == claim_id,
            EmergencyDispatchClaim.status == "IN_PROGRESS",
        )
        .values(
            status="COMPLETED",
            lease_expires_at=None,
            last_error=None,
            updated_at=utc_now(),
        )
    )

    db.commit()

    return result.rowcount == 1


def fail_dispatch_claim(
    db: Session,
    claim_id: int,
    error_message: str,
) -> bool:
    """Mark a failed attempt as retryable."""

    result = db.execute(
        update(EmergencyDispatchClaim)
        .where(
            EmergencyDispatchClaim.id == claim_id,
            EmergencyDispatchClaim.status == "IN_PROGRESS",
        )
        .values(
            status="FAILED",
            lease_expires_at=None,
            last_error=str(error_message)[:4000],
            updated_at=utc_now(),
        )
    )

    db.commit()

    return result.rowcount == 1
