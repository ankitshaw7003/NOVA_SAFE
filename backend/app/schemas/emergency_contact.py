from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class EmergencyContact(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    phone_number: str = Field(..., min_length=7, max_length=20)
    relationship: str = Field(..., min_length=1, max_length=50)
    priority: Literal["primary", "secondary"] = "secondary"
    is_active: bool = True


class EmergencyContactCreate(EmergencyContact):
    pass


class EmergencyContactUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    phone_number: str | None = Field(default=None, min_length=7, max_length=20)
    relationship: str | None = Field(default=None, min_length=1, max_length=50)
    priority: Literal["primary", "secondary"] | None = None
    is_active: bool | None = None


class EmergencyContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    phone_number: str
    relationship: str
    priority: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class EmergencyContactList(BaseModel):
    contacts: list[EmergencyContact] = Field(
        default_factory=list,
        max_length=5,
    )


class EmergencyContactAlert(BaseModel):
    contact_name: str
    phone_number: str
    relationship: str
    priority: str
    message: str
