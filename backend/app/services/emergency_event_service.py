from backend.app.ai.emergency_decision import (
    EmergencyDecision,
)
from backend.app.models.emergency_event import (
    EmergencyEvent,
    create_emergency_event,
)


def process_emergency_decision(
    decision: EmergencyDecision,
) -> EmergencyEvent | None:
    if not decision.emergency_action_required:
        return None

    return create_emergency_event(
        event_type=decision.event_type,
        confidence=decision.confidence,
        severity=decision.severity,
        risk_score=decision.risk_score,
        risk_level=decision.risk_level,
        confirmed=decision.confirmed,
        emergency_action_required=(
            decision.emergency_action_required
        ),
    )
