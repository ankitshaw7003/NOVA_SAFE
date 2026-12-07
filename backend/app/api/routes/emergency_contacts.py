from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.emergency_contact import (
    EmergencyContactCreate,
    EmergencyContactResponse,
    EmergencyContactUpdate,
)
from app.services.emergency_contact_crud_service import (
    create_emergency_contact,
    delete_emergency_contact,
    get_emergency_contact,
    list_emergency_contacts,
    update_emergency_contact,
)


router = APIRouter(
    prefix="/emergency-contacts",
    tags=["Emergency Contacts"],
)


DatabaseSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.post(
    "",
    response_model=EmergencyContactResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_emergency_contact(
    contact_data: EmergencyContactCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return create_emergency_contact(
            db=db,
            user_id=current_user.id,
            contact_data=contact_data,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "",
    response_model=list[EmergencyContactResponse],
)
def get_emergency_contacts(
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return list_emergency_contacts(
        db=db,
        user_id=current_user.id,
    )


@router.get(
    "/{contact_id}",
    response_model=EmergencyContactResponse,
)
def get_emergency_contact_by_id(
    contact_id: int,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    contact = get_emergency_contact(
        db=db,
        user_id=current_user.id,
        contact_id=contact_id,
    )

    if contact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Emergency contact not found.",
        )

    return contact


@router.patch(
    "/{contact_id}",
    response_model=EmergencyContactResponse,
)
def edit_emergency_contact(
    contact_id: int,
    contact_data: EmergencyContactUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        contact = update_emergency_contact(
            db=db,
            user_id=current_user.id,
            contact_id=contact_id,
            contact_data=contact_data,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if contact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Emergency contact not found.",
        )

    return contact


@router.delete(
    "/{contact_id}",
)
def remove_emergency_contact(
    contact_id: int,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    deleted = delete_emergency_contact(
        db=db,
        user_id=current_user.id,
        contact_id=contact_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Emergency contact not found.",
        )

    return {
        "success": True,
        "message": "Emergency contact deleted successfully.",
    }
