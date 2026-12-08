from datetime import datetime, timezone

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.notification_outbox import NotificationOutbox


def _normalize_datetime(value: datetime) -> datetime:
    """
    Convert datetime values to naive UTC.

    SQLite commonly returns timezone-naive datetime values even
    when the SQLAlchemy column is configured with timezone=True.
    """

    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(
            tzinfo=None
        )

    return value


def get_notification_outbox_stats(
    db: Session,
    now: datetime | None = None,
) -> dict[str, int | None]:
    """
    Return read-only operational statistics for the notification
    outbox.

    The function does not claim jobs, update statuses, modify leases,
    commit transactions, or expose recipient information.

    Metrics:
    - pending_count
    - due_retry_count
    - processing_count
    - expired_lease_count
    - sent_count
    - delivered_count
    - failed_count
    - oldest_pending_age_seconds
    """

    if db.get_bind().dialect.name != "sqlite":
        raise RuntimeError(
            "Notification outbox monitoring currently requires SQLite."
        )

    current_time = _normalize_datetime(
        now or datetime.now(timezone.utc)
    )

    pending_count = (
        db.query(func.count(NotificationOutbox.id))
        .filter(
            NotificationOutbox.status == "PENDING"
        )
        .scalar()
    )

    due_retry_count = (
        db.query(func.count(NotificationOutbox.id))
        .filter(
            NotificationOutbox.status == "RETRY",
            or_(
                NotificationOutbox.next_attempt_at.is_(None),
                NotificationOutbox.next_attempt_at <= current_time,
            ),
        )
        .scalar()
    )

    processing_count = (
        db.query(func.count(NotificationOutbox.id))
        .filter(
            NotificationOutbox.status == "PROCESSING"
        )
        .scalar()
    )

    expired_lease_count = (
        db.query(func.count(NotificationOutbox.id))
        .filter(
            NotificationOutbox.status == "PROCESSING",
            NotificationOutbox.lease_expires_at.isnot(None),
            NotificationOutbox.lease_expires_at <= current_time,
        )
        .scalar()
    )

    sent_count = (
        db.query(func.count(NotificationOutbox.id))
        .filter(
            NotificationOutbox.status == "SENT"
        )
        .scalar()
    )

    delivered_count = (
        db.query(func.count(NotificationOutbox.id))
        .filter(
            NotificationOutbox.status == "DELIVERED"
        )
        .scalar()
    )

    failed_count = (
        db.query(func.count(NotificationOutbox.id))
        .filter(
            NotificationOutbox.status == "FAILED"
        )
        .scalar()
    )

    oldest_pending_created_at = (
        db.query(func.min(NotificationOutbox.created_at))
        .filter(
            NotificationOutbox.status == "PENDING"
        )
        .scalar()
    )

    oldest_pending_age_seconds = None

    if oldest_pending_created_at is not None:
        oldest_pending_created_at = _normalize_datetime(
            oldest_pending_created_at
        )

        age_seconds = (
            current_time - oldest_pending_created_at
        ).total_seconds()

        oldest_pending_age_seconds = max(
            0,
            int(age_seconds),
        )

    return {
        "pending_count": int(pending_count or 0),
        "due_retry_count": int(due_retry_count or 0),
        "processing_count": int(processing_count or 0),
        "expired_lease_count": int(expired_lease_count or 0),
        "sent_count": int(sent_count or 0),
        "delivered_count": int(delivered_count or 0),
        "failed_count": int(failed_count or 0),
        "oldest_pending_age_seconds": oldest_pending_age_seconds,
    }
