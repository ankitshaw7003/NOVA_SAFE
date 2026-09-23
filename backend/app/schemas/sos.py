from typing import Literal

from pydantic import BaseModel, Field


class SOSRequest(BaseModel):
    activation_method: Literal[
        "manual",
        "voice",
        "hardware",
        "ai_detection",
    ]

    event_type: Literal[
        "unknown",
        "fall",
        "accident",
        "fire",
        "smoke",
        "medical",
        "abnormal_activity",
        "personal_threat",
    ] = "unknown"

    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    impact_score: float = Field(default=0.0, ge=0.0, le=1.0)
    abnormal_activity_score: float = Field(default=0.0, ge=0.0, le=1.0)
    fire_smoke_score: float = Field(default=0.0, ge=0.0, le=1.0)


class SOSResponse(BaseModel):
    success: bool
    risk_level: Literal[
        "Safe",
        "Low",
        "Medium",
        "High",
        "Critical",
    ]
    risk_score: float
    message: str
    emergency_action_required: bool
