from typing import Literal

from pydantic import BaseModel, Field


class EmergencyContact(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
    )

    phone_number: str = Field(
        ...,
        min_length=7,
        max_length=20,
    )

    relationship: str = Field(
        ...,
        min_length=1,
        max_length=50,
    )

    priority: Literal[
        "primary",
        "secondary",
    ] = "secondary"

    is_active: bool = True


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

