
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


DispatchStatus = Literal[
    "PREPARED",
    "SENT",
    "DELIVERED",
    "FAILED",
]

DispatchChannel = Literal[
    "sms",
    "voice_call",
    "push_notification",
]


class EmergencyAlertDispatchItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    emergency_event_id: int
    recipient_type: str
    recipient_name: str
    recipient_phone: str | None
    relationship: str | None
    channel: DispatchChannel
    priority: str
    provider: str
    status: DispatchStatus
    provider_message: str | None
    attempt_number: int
    created_at: datetime


class EmergencyAlertDispatchHistoryResponse(BaseModel):
    success: bool
    emergency_event_id: int
    total: int
    dispatches: list[EmergencyAlertDispatchItem]

