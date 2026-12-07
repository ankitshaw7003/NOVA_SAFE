import hashlib

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.emergency_event import EmergencyEventRecord
from app.models.notification_outbox import NotificationOutbox
from app.services.dispatch_claim_service import create_recipient_key
from app.services.emergency_alert_service import EmergencyAlert


SUPPORTED_CHANNELS = (
    "sms",
    "voice_call",
    "push_notification",
)


def create_idempotency_key(
    emergency_event_id: int,
    recipient_key: str,
    channel: str,
) -> str:
    raw_value = (
        f"{emergency_event_id}:{recipient_key}:{channel}"
    )

    return hashlib.sha256(
        raw_value.encode("utf-8")
    ).hexdigest()


def enqueue_emergency_alerts(
    alerts: list[EmergencyAlert],
    db: Session,
    emergency_event_id: int,
    commit: bool = True,
) -> list[NotificationOutbox]:
    """
    Persist notification jobs without contacting external providers.

    Jobs are unique for each emergency event, recipient and channel.

    By default, this function commits its own transaction to preserve
    existing behavior.

    Set commit=False when the caller needs to commit the event and
    its notification jobs atomically.
    """

    if db.get_bind().dialect.name != "sqlite":
        raise RuntimeError(
            "Notification outbox currently requires SQLite."
        )

    event = db.get(
        EmergencyEventRecord,
        emergency_event_id,
    )

    if event is None:
        raise ValueError(
            f"Emergency event {emergency_event_id} does not exist."
        )

    rows = []
    idempotency_keys = []

    for alert in alerts:
        recipient_key = create_recipient_key(
            recipient_type=alert.recipient_type,
            recipient_phone=alert.recipient_phone,
            recipient_name=alert.recipient_name,
        )

        for channel in SUPPORTED_CHANNELS:
            idempotency_key = create_idempotency_key(
                emergency_event_id=emergency_event_id,
                recipient_key=recipient_key,
                channel=channel,
            )

            idempotency_keys.append(idempotency_key)

            rows.append(
                {
                    "emergency_event_id": emergency_event_id,
                    "idempotency_key": idempotency_key,
                    "recipient_type": alert.recipient_type,
                    "recipient_key": recipient_key,
                    "recipient_name": alert.recipient_name,
                    "recipient_phone": alert.recipient_phone,
                    "relationship": alert.relationship,
                    "channel": channel,
                    "priority": alert.priority,
                    "message": alert.message,
                    "status": "PENDING",
                    "attempt_count": 0,
                    "max_attempts": 5,
                }
            )

    if not rows:
        return []

    try:
        statement = (
            sqlite_insert(NotificationOutbox)
            .values(rows)
            .on_conflict_do_nothing(
                index_elements=[
                    NotificationOutbox.idempotency_key
                ]
            )
        )

        db.execute(statement)
        db.flush()

        jobs = (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.idempotency_key.in_(
                    idempotency_keys
                )
            )
            .all()
        )

        jobs_by_key = {
            job.idempotency_key: job
            for job in jobs
        }

        result = [
            jobs_by_key[key]
            for key in idempotency_keys
            if key in jobs_by_key
        ]

        if commit:
            db.commit()

        return result

    except Exception:
        if commit:
            db.rollback()

        raise
