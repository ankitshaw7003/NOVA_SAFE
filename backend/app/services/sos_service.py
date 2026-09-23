from backend.app.schemas.sos import SOSRequest, SOSResponse


def calculate_risk_score(request: SOSRequest) -> float:
    """
    Calculate an emergency risk score from 0.0 to 1.0.

    This is the initial backend rule engine.
    AI models can provide the scores used here later.
    """

    event_scores = {
        "unknown": 0.10,
        "fall": 0.60,
        "accident": 0.85,
        "fire": 0.90,
        "smoke": 0.70,
        "medical": 0.80,
        "abnormal_activity": 0.55,
        "personal_threat": 0.85,
    }

    event_score = event_scores.get(request.event_type, 0.10)

    score = max(
        event_score,
        request.impact_score,
        request.abnormal_activity_score,
        request.fire_smoke_score,
    )

    return round(score, 2)


def determine_risk_level(score: float) -> str:
    """Convert a numerical risk score into a NOVA SAFE risk level."""

    if score >= 0.85:
        return "Critical"

    if score >= 0.65:
        return "High"

    if score >= 0.40:
        return "Medium"

    if score >= 0.20:
        return "Low"

    return "Safe"


def process_sos(request: SOSRequest) -> SOSResponse:
    """Process an SOS event and determine the required response."""

    risk_score = calculate_risk_score(request)
    risk_level = determine_risk_level(risk_score)

    emergency_action_required = risk_level in {
        "High",
        "Critical",
    }

    if risk_level == "Critical":
        message = "Critical emergency detected. Immediate emergency response required."

    elif risk_level == "High":
        message = "High-risk emergency detected. Emergency response recommended."

    elif risk_level == "Medium":
        message = "Potential emergency detected. Further assessment required."

    elif risk_level == "Low":
        message = "Low-risk event detected. Continue monitoring."

    else:
        message = "No significant emergency risk detected."

    return SOSResponse(
        success=True,
        risk_level=risk_level,
        risk_score=risk_score,
        message=message,
        emergency_action_required=emergency_action_required,
    )
