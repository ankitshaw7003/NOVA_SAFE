from dataclasses import dataclass
from datetime import datetime


@dataclass
class EmergencyEvent:
    event_type: str
    confidence: float
    severity: float
    risk_score: float
    risk_level: str
    confirmed: bool
    emergency_action_required: bool
    created_at: datetime


def create_emergency_event(
    event_type: str,
    confidence: float,
    severity: float,
    risk_score: float,
    risk_level: str,
    confirmed: bool,
    emergency_action_required: bool,
) -> EmergencyEvent:
    return EmergencyEvent(
        event_type=event_type,
        confidence=round(confidence, 2),
        severity=round(severity, 2),
        risk_score=round(risk_score, 2),
        risk_level=risk_level,
        confirmed=confirmed,
        emergency_action_required=(
            emergency_action_required
        ),
        created_at=datetime.utcnow(),
    )
