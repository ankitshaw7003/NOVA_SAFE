from dataclasses import dataclass
from datetime import datetime, timezone

from backend.app.ai.emergency_decision import EmergencyDecision
from backend.app.models.emergency_event import EmergencyEvent


@dataclass
class EmergencyResponse:
    event_type: str
    risk_level: str
    confidence: float
    severity: float
    risk_score: float
    confirmed: bool
    latitude: float | None
    longitude: float | None
    emergency_action_required: bool
    alert_message: str
    created_at: datetime


def build_alert_message(
    decision: EmergencyDecision,
    latitude: float | None,
    longitude: float | None,
) -> str:
    location_text = "Location unavailable"

    if latitude is not None and longitude is not None:
        location_text = (
            f"Location: {latitude}, {longitude}"
        )

    return (
        f"NOVA SAFE ALERT: "
        f"{decision.event_type.upper()} emergency detected. "
        f"Risk level: {decision.risk_level}. "
        f"Confidence: {decision.confidence}. "
        f"Severity: {decision.severity}. "
        f"{location_text}"
    )


def prepare_emergency_response(
    decision: EmergencyDecision,
    event: EmergencyEvent,
    latitude: float | None = None,
    longitude: float | None = None,
) -> EmergencyResponse:
    alert_message = build_alert_message(
        decision=decision,
        latitude=latitude,
        longitude=longitude,
    )

    return EmergencyResponse(
        event_type=event.event_type,
        risk_level=event.risk_level,
        confidence=event.confidence,
        severity=event.severity,
        risk_score=event.risk_score,
        confirmed=event.confirmed,
        latitude=latitude,
        longitude=longitude,
        emergency_action_required=(
            event.emergency_action_required
        ),
        alert_message=alert_message,
        created_at=datetime.now(timezone.utc),
    )
