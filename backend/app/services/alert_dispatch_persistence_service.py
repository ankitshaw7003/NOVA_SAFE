
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.emergency_alert_dispatch import EmergencyAlertDispatch
from app.models.emergency_event import EmergencyEventRecord


def persist_alert_dispatch(
    db: Session,
    emergency_event_id: int,
    recipient_type: str,
    recipient_name: str,
    recipient_phone: str | None,
    relationship: str | None,
    channel: str,
    priority: str,
    provider: str,
    status: str,
    provider_message: str | None,
) -> EmergencyAlertDispatch:
    """
    Persist one alert-channel attempt.

    Attempt numbers are maintained independently for each
    recipient and channel within an emergency event.
    """

    normalized_status = status.upper()

    allowed_statuses = {
        "PREPARED",
        "SENT",
        "DELIVERED",
        "FAILED",
    }

    if normalized_status not in allowed_statuses:
        raise ValueError(
            f"Unsupported dispatch status: {status}"
        )

    event = db.get(
        EmergencyEventRecord,
        emergency_event_id,
    )

    if event is None:
        raise ValueError(
            f"Emergency event {emergency_event_id} does not exist."
        )

    previous_attempt = (
        db.query(
            func.max(EmergencyAlertDispatch.attempt_number)
        )
        .filter(
            EmergencyAlertDispatch.emergency_event_id
            == emergency_event_id,
            EmergencyAlertDispatch.recipient_phone
            == recipient_phone,
            EmergencyAlertDispatch.channel == channel,
        )
        .scalar()
    )

    attempt_number = (previous_attempt or 0) + 1

    dispatch = EmergencyAlertDispatch(
        emergency_event_id=emergency_event_id,
        recipient_type=recipient_type,
        recipient_name=recipient_name,
        recipient_phone=recipient_phone,
        relationship=relationship,
        channel=channel,
        priority=priority,
        provider=provider,
        status=normalized_status,
        provider_message=provider_message,
        attempt_number=attempt_number,
    )

    try:
        db.add(dispatch)
        db.commit()
        db.refresh(dispatch)

    except Exception:
        db.rollback()
        raise

    return dispatch


def list_event_dispatches(
    db: Session,
    user_id: int,
    emergency_event_id: int,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[EmergencyAlertDispatch], int]:
    """
    Return dispatch history only when the event belongs
    to the authenticated user.
    """

    query = (
        db.query(EmergencyAlertDispatch)
        .join(
            EmergencyEventRecord,
            EmergencyAlertDispatch.emergency_event_id
            == EmergencyEventRecord.id,
        )
        .filter(
            EmergencyEventRecord.id == emergency_event_id,
            EmergencyEventRecord.user_id == user_id,
        )
    )

    total = query.count()

    dispatches = (
        query
        .order_by(
            EmergencyAlertDispatch.created_at.desc(),
            EmergencyAlertDispatch.id.desc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )

    return dispatches, total

