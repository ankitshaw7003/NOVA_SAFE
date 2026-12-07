from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.emergency_contact import EmergencyContact as EmergencyContactModel
from app.schemas.emergency_contact import (
    EmergencyContact,
    EmergencyContactCreate,
    EmergencyContactUpdate,
)
from app.services.emergency_contact_service import (
    validate_emergency_contacts,
)


def _get_user_contacts(
    db: Session,
    user_id: int,
) -> list[EmergencyContactModel]:
    statement = (
        select(EmergencyContactModel)
        .where(EmergencyContactModel.user_id == user_id)
        .order_by(EmergencyContactModel.id)
    )

    return list(db.scalars(statement).all())


def _validate_contact_set(
    db: Session,
    user_id: int,
    candidate: EmergencyContact,
    exclude_contact_id: int | None = None,
) -> None:
    existing_contacts = _get_user_contacts(db, user_id)

    contact_schemas = [
        EmergencyContact(
            name=contact.name,
            phone_number=contact.phone_number,
            relationship=contact.relationship,
            priority=contact.priority,
            is_active=contact.is_active,
        )
        for contact in existing_contacts
        if contact.id != exclude_contact_id
    ]

    contact_schemas.append(candidate)

    validate_emergency_contacts(contact_schemas)


def list_emergency_contacts(
    db: Session,
    user_id: int,
) -> list[EmergencyContactModel]:
    return _get_user_contacts(db, user_id)


def get_emergency_contact(
    db: Session,
    user_id: int,
    contact_id: int,
) -> EmergencyContactModel | None:
    statement = select(EmergencyContactModel).where(
        EmergencyContactModel.id == contact_id,
        EmergencyContactModel.user_id == user_id,
    )

    return db.scalar(statement)


def create_emergency_contact(
    db: Session,
    user_id: int,
    contact_data: EmergencyContactCreate,
) -> EmergencyContactModel:
    candidate = EmergencyContact(**contact_data.model_dump())

    _validate_contact_set(
        db=db,
        user_id=user_id,
        candidate=candidate,
    )

    contact = EmergencyContactModel(
        user_id=user_id,
        **contact_data.model_dump(),
    )

    db.add(contact)

    try:
        db.commit()
        db.refresh(contact)
    except Exception:
        db.rollback()
        raise

    return contact


def update_emergency_contact(
    db: Session,
    user_id: int,
    contact_id: int,
    contact_data: EmergencyContactUpdate,
) -> EmergencyContactModel | None:
    contact = get_emergency_contact(
        db=db,
        user_id=user_id,
        contact_id=contact_id,
    )

    if contact is None:
        return None

    updates = contact_data.model_dump(exclude_unset=True)

    if any(value is None for value in updates.values()):
        raise ValueError("Contact fields cannot be null.")

    updated_values = {
        "name": contact.name,
        "phone_number": contact.phone_number,
        "relationship": contact.relationship,
        "priority": contact.priority,
        "is_active": contact.is_active,
    }

    updated_values.update(updates)

    candidate = EmergencyContact(**updated_values)

    _validate_contact_set(
        db=db,
        user_id=user_id,
        candidate=candidate,
        exclude_contact_id=contact_id,
    )

    for field, value in updates.items():
        setattr(contact, field, value)

    try:
        db.commit()
        db.refresh(contact)
    except Exception:
        db.rollback()
        raise

    return contact


def delete_emergency_contact(
    db: Session,
    user_id: int,
    contact_id: int,
) -> bool:
    contact = get_emergency_contact(
        db=db,
        user_id=user_id,
        contact_id=contact_id,
    )

    if contact is None:
        return False

    db.delete(contact)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return True
