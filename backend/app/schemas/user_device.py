from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserDeviceRegisterRequest(BaseModel):
    fcm_token: str = Field(
        min_length=20,
        max_length=4096,
    )

    platform: Literal["android", "ios", "web"]

    device_name: str | None = Field(
        default=None,
        max_length=120,
    )

    @field_validator("fcm_token")
    @classmethod
    def validate_fcm_token(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("FCM token cannot be empty.")

        if any(character.isspace() for character in value):
            raise ValueError("FCM token cannot contain whitespace.")

        return value

    @field_validator("device_name")
    @classmethod
    def normalize_device_name(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        value = value.strip()

        return value or None


class UserDeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    device_name: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_seen_at: datetime


class UserDeviceDeactivationResponse(BaseModel):
    success: bool
    message: str
    device_id: int
