from backend.app.ai.emergency_detector import detect_emergency
from backend.app.schemas.sos import SOSRequest, SOSResponse


def calculate_risk_score(request: SOSRequest) -> float:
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

    event_score = event_scores.get(
        request.event_type,
        0.10,
    )

    score = max(
        event_score,
        request.impact_score,
        request.abnormal_activity_score,
        request.fire_smoke_score,
    )

    return round(score, 2)


def calculate_ai_risk_score(
    event_type: str,
    confidence: float,
    severity: float,
    confirmed: bool,
) -> float:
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

    event_score = event_scores.get(
        event_type,
        0.10,
    )

    confidence = max(
        0.0,
        min(1.0, confidence),
    )

    severity = max(
        0.0,
        min(1.0, severity),
    )

    if event_type == "accident":
        ai_score = (
            confidence * 0.40
            + severity * 0.60
        )
    else:
        ai_score = confidence

    if confirmed:
        ai_score += 0.10

    risk_score = max(
        event_score,
        ai_score,
    )

    return round(
        min(1.0, risk_score),
        2,
    )


def determine_risk_level(score: float) -> str:
    if score >= 0.85:
        return "Critical"

    if score >= 0.65:
        return "High"

    if score >= 0.40:
        return "Medium"

    if score >= 0.20:
        return "Low"

    return "Safe"


def build_risk_message(
    risk_level: str,
) -> str:
    if risk_level == "Critical":
        return (
            "Critical emergency detected. "
            "Immediate emergency response required."
        )

    if risk_level == "High":
        return (
            "High-risk emergency detected. "
            "Emergency response recommended."
        )

    if risk_level == "Medium":
        return (
            "Potential emergency detected. "
            "Further assessment required."
        )

    if risk_level == "Low":
        return (
            "Low-risk event detected. "
            "Continue monitoring."
        )

    return (
        "No significant emergency risk detected."
    )


def process_sos(
    request: SOSRequest,
) -> SOSResponse:
    ai_result = detect_emergency(
        impact_score=request.impact_score,
        abnormal_activity_score=(
            request.abnormal_activity_score
        ),
        fire_smoke_score=request.fire_smoke_score,
    )

    event_type = request.event_type

    if (
        request.activation_method == "ai_detection"
        and event_type == "unknown"
    ):
        event_type = ai_result.event_type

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

    event_score = event_scores.get(
        event_type,
        0.10,
    )

    risk_score = round(
        max(
            event_score,
            ai_result.impact_score,
            ai_result.abnormal_activity_score,
            ai_result.fire_smoke_score,
        ),
        2,
    )

    risk_level = determine_risk_level(
        risk_score
    )

    emergency_action_required = risk_level in {
        "High",
        "Critical",
    }

    message = build_risk_message(
        risk_level
    )

    return SOSResponse(
        success=True,
        risk_level=risk_level,
        risk_score=risk_score,
        message=message,
        emergency_action_required=(
            emergency_action_required
        ),
    )
