import math
from dataclasses import dataclass


@dataclass
class EmergencyDecision:
    event_type: str
    confidence: float
    severity: float
    confirmed: bool
    risk_score: float
    risk_level: str
    emergency_action_required: bool
    message: str


EVENT_BASE_SCORES = {
    "unknown": 0.10,
    "fall": 0.60,
    "accident": 0.85,
    "fire": 0.90,
    "smoke": 0.70,
    "medical": 0.80,
    "abnormal_activity": 0.55,
    "personal_threat": 0.85,
}


def normalize_score(value: float, name: str) -> float:
    if not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")

    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")

    return max(0.0, min(1.0, float(value)))


def calculate_decision_score(
    event_type: str,
    confidence: float,
    severity: float,
    confirmed: bool,
) -> float:
    confidence = normalize_score(confidence, "confidence")
    severity = normalize_score(severity, "severity")

    event_score = EVENT_BASE_SCORES.get(
        event_type,
        EVENT_BASE_SCORES["unknown"],
    )

    if event_type == "accident":
        score = confidence * 0.40 + severity * 0.60

    elif event_type in {"fall", "abnormal_activity"}:
        score = confidence * 0.70 + event_score * 0.30

    else:
        score = confidence

    if confirmed:
        score += 0.10

    return round(max(0.0, min(1.0, score)), 2)


def determine_risk_level(risk_score: float) -> str:
    risk_score = normalize_score(risk_score, "risk_score")

    if risk_score >= 0.85:
        return "Critical"

    if risk_score >= 0.65:
        return "High"

    if risk_score >= 0.40:
        return "Medium"

    if risk_score >= 0.20:
        return "Low"

    return "Safe"


def build_emergency_message(
    risk_level: str,
    event_type: str,
) -> str:
    if risk_level == "Critical":
        return (
            f"Critical {event_type} emergency detected. "
            "Immediate emergency response required."
        )

    if risk_level == "High":
        return (
            f"High-risk {event_type} detected. "
            "Emergency response recommended."
        )

    if risk_level == "Medium":
        return (
            f"Potential {event_type} emergency detected. "
            "Further assessment required."
        )

    if risk_level == "Low":
        return (
            f"Low-risk {event_type} detected. "
            "Continue monitoring."
        )

    return "No significant emergency risk detected."


def make_emergency_decision(
    event_type: str,
    confidence: float,
    severity: float = 0.0,
    confirmed: bool = False,
) -> EmergencyDecision:
    if not isinstance(event_type, str) or not event_type.strip():
        raise ValueError("event_type must be a non-empty string")

    if not isinstance(confirmed, bool):
        raise ValueError("confirmed must be a boolean")

    confidence = normalize_score(confidence, "confidence")
    severity = normalize_score(severity, "severity")

    risk_score = calculate_decision_score(
        event_type=event_type,
        confidence=confidence,
        severity=severity,
        confirmed=confirmed,
    )

    risk_level = determine_risk_level(risk_score)

    emergency_action_required = risk_level in {
        "High",
        "Critical",
    }

    message = build_emergency_message(
        risk_level=risk_level,
        event_type=event_type,
    )

    return EmergencyDecision(
        event_type=event_type,
        confidence=round(confidence, 2),
        severity=round(severity, 2),
        confirmed=confirmed,
        risk_score=risk_score,
        risk_level=risk_level,
        emergency_action_required=emergency_action_required,
        message=message,
    )
