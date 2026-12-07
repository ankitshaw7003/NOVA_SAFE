from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.emergency_event import (
    EmergencyEvent,
    EmergencyEventRecord,
)


ALLOWED_STATUS_TRANSITIONS = {
    "ACTIVE": {
        "ACKNOWLEDGED",
        "RESOLVED",
        "CANCELLED",
    },
    "ACKNOWLEDGED": {
        "RESOLVED",
        "CANCELLED",
    },
    "RESOLVED": set(),
    "CANCELLED": set(),
}


class InvalidEmergencyEventTransitionError(Exception):
    pass


def persist_emergency_event(
    db: Session,
    user_id: int,
    event: EmergencyEvent,
    latitude: float | None = None,
    longitude: float | None = None,
    commit: bool = True,
) -> EmergencyEventRecord:
    """
    Persist an emergency event.

    By default, this function commits immediately to preserve its
    existing behavior.

    Set commit=False when the caller needs to include this event
    in a larger transaction, such as event plus notification outbox.
    """

    record = EmergencyEventRecord(
        user_id=user_id,
        emergency_type=event.event_type,
        confidence=event.confidence,
        severity=event.severity,
        risk_level=event.risk_level,
        risk_score=event.risk_score,
        confirmed=event.confirmed,
        emergency_action_required=(
            event.emergency_action_required
        ),
        latitude=latitude,
        longitude=longitude,
        status="ACTIVE",
        created_at=event.created_at,
    )

    try:
        db.add(record)

        if commit:
            db.commit()
            db.refresh(record)
        else:
            # Obtain the database-generated event ID without
            # committing the caller's transaction.
            db.flush()

        return record

    except Exception:
        if commit:
            db.rollback()

        raise


def list_user_emergency_events(
    db: Session,
    user_id: int,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[EmergencyEventRecord], int]:
    total = db.scalar(
        select(func.count(EmergencyEventRecord.id)).where(
            EmergencyEventRecord.user_id == user_id
        )
    ) or 0

    statement = (
        select(EmergencyEventRecord)
        .where(EmergencyEventRecord.user_id == user_id)
        .order_by(
            EmergencyEventRecord.created_at.desc(),
            EmergencyEventRecord.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )

    events = list(db.scalars(statement).all())

    return events, total


def get_user_emergency_event(
    db: Session,
    user_id: int,
    event_id: int,
) -> EmergencyEventRecord | None:
    statement = select(EmergencyEventRecord).where(
        EmergencyEventRecord.id == event_id,
        EmergencyEventRecord.user_id == user_id,
    )

    return db.scalar(statement)


def update_user_emergency_event_status(
    db: Session,
    user_id: int,
    event_id: int,
    new_status: str,
) -> EmergencyEventRecord | None:
    event = get_user_emergency_event(
        db=db,
        user_id=user_id,
        event_id=event_id,
    )

    if event is None:
        return None

    allowed_statuses = ALLOWED_STATUS_TRANSITIONS.get(
        event.status,
        set(),
    )

    if new_status not in allowed_statuses:
        raise InvalidEmergencyEventTransitionError(
            f"Cannot change emergency event status "
            f"from {event.status} to {new_status}."
        )

    try:
        event.status = new_status

        db.commit()
        db.refresh(event)

        return event

    except Exception:
        db.rollback()
        raise
