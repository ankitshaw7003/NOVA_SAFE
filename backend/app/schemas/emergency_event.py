from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


EmergencyEventStatus = Literal[
    "ACTIVE",
    "ACKNOWLEDGED",
    "RESOLVED",
    "CANCELLED",
]

EmergencyEventStatusUpdate = Literal[
    "ACKNOWLEDGED",
    "RESOLVED",
    "CANCELLED",
]


class EmergencyEventHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    emergency_type: str
    confidence: float | None
    severity: float | None
    risk_level: str
    risk_score: float
    confirmed: bool | None
    emergency_action_required: bool | None
    latitude: float | None
    longitude: float | None
    status: EmergencyEventStatus
    created_at: datetime | None


class EmergencyEventHistoryResponse(BaseModel):
    success: bool
    total: int
    events: list[EmergencyEventHistoryItem]


class EmergencyEventDetailResponse(BaseModel):
    success: bool
    event: EmergencyEventHistoryItem


class EmergencyEventStatusUpdateRequest(BaseModel):
    status: EmergencyEventStatusUpdate


class EmergencyEventStatusUpdateResponse(BaseModel):
    success: bool
    message: str
    event: EmergencyEventHistoryItem
