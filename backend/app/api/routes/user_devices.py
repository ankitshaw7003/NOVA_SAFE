from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.user_device import (
    UserDeviceDeactivationResponse,
    UserDeviceRegisterRequest,
    UserDeviceResponse,
)
from app.services.user_device_service import (
    DeviceTokenOwnershipError,
    UserDeviceNotFoundError,
    deactivate_device,
    list_user_devices,
    register_device,
)


router = APIRouter(
    prefix="/devices",
    tags=["User Devices"],
)

DatabaseSession = Annotated[
    Session,
    Depends(get_db),
]

AuthenticatedUser = Annotated[
    User,
    Depends(get_current_user),
]


@router.post(
    "/register",
    response_model=UserDeviceResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user_device(
    payload: UserDeviceRegisterRequest,
    db: DatabaseSession,
    current_user: AuthenticatedUser,
):
    try:
        device = register_device(
            db=db,
            user_id=current_user.id,
            fcm_token=payload.fcm_token,
            platform=payload.platform,
            device_name=payload.device_name,
        )

        return device

    except DeviceTokenOwnershipError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "",
    response_model=list[UserDeviceResponse],
)
def get_user_devices(
    db: DatabaseSession,
    current_user: AuthenticatedUser,
):
    return list_user_devices(
        db=db,
        user_id=current_user.id,
    )


@router.delete(
    "/{device_id}",
    response_model=UserDeviceDeactivationResponse,
)
def deactivate_user_device(
    device_id: int,
    db: DatabaseSession,
    current_user: AuthenticatedUser,
):
    try:
        device = deactivate_device(
            db=db,
            user_id=current_user.id,
            device_id=device_id,
        )

        return UserDeviceDeactivationResponse(
            success=True,
            message="Device deactivated successfully.",
            device_id=device.id,
        )

    except UserDeviceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
