import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user_device import UserDevice


class DeviceTokenOwnershipError(Exception):
    pass


class UserDeviceNotFoundError(Exception):
    pass


def _hash_token(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def register_device(
    db: Session,
    user_id: int,
    fcm_token: str,
    platform: str,
    device_name: str | None = None,
) -> UserDevice:
    token_hash = _hash_token(fcm_token)
    now = datetime.now(timezone.utc)

    existing_device = db.scalar(
        select(UserDevice).where(
            UserDevice.token_hash == token_hash
        )
    )

    if existing_device is not None:
        if existing_device.user_id != user_id:
            raise DeviceTokenOwnershipError(
                "This device token is already registered "
                "to another account."
            )

        existing_device.fcm_token = fcm_token
        existing_device.platform = platform
        existing_device.device_name = device_name
        existing_device.is_active = True
        existing_device.updated_at = now
        existing_device.last_seen_at = now

        db.commit()
        db.refresh(existing_device)

        return existing_device

    device = UserDevice(
        user_id=user_id,
        fcm_token=fcm_token,
        token_hash=token_hash,
        platform=platform,
        device_name=device_name,
        is_active=True,
        created_at=now,
        updated_at=now,
        last_seen_at=now,
    )

    db.add(device)

    try:
        db.commit()
        db.refresh(device)
        return device

    except IntegrityError:
        db.rollback()

        existing_device = db.scalar(
            select(UserDevice).where(
                UserDevice.token_hash == token_hash
            )
        )

        if existing_device is None:
            raise

        if existing_device.user_id != user_id:
            raise DeviceTokenOwnershipError(
                "This device token is already registered "
                "to another account."
            )

        existing_device.platform = platform
        existing_device.device_name = device_name
        existing_device.is_active = True
        existing_device.updated_at = now
        existing_device.last_seen_at = now

        db.commit()
        db.refresh(existing_device)

        return existing_device


def list_user_devices(
    db: Session,
    user_id: int,
) -> list[UserDevice]:
    statement = (
        select(UserDevice)
        .where(UserDevice.user_id == user_id)
        .order_by(UserDevice.created_at.desc())
    )

    return list(db.scalars(statement).all())


def deactivate_device(
    db: Session,
    user_id: int,
    device_id: int,
) -> UserDevice:
    device = db.scalar(
        select(UserDevice).where(
            UserDevice.id == device_id,
            UserDevice.user_id == user_id,
        )
    )

    if device is None:
        raise UserDeviceNotFoundError(
            "Device not found."
        )

    device.is_active = False
    device.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(device)

    return device
