from dataclasses import dataclass
import math

from app.ai.accident_detector import (
    calculate_accident_severity,
    detect_accident,
)
from app.ai.abnormal_activity_detector import (
    detect_abnormal_activity,
)
from app.ai.fall_detector import detect_fall
from app.schemas.sensor import SensorData


@dataclass
class AIInferenceResult:
    event_type: str
    confidence: float
    severity: float
    fall_detected: bool
    accident_detected: bool
    abnormal_activity_detected: bool


EVENT_PRIORITY = {
    "accident": 3,
    "fall": 2,
    "abnormal_activity": 1,
}


def _normalize_confidence(value: float) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        raise ValueError("Detector confidence must be numeric")

    if not math.isfinite(confidence):
        raise ValueError("Detector confidence must be finite")

    return max(0.0, min(1.0, confidence))


def run_ai_inference(
    sensor: SensorData,
) -> AIInferenceResult:
    fall_detected, fall_confidence = detect_fall(sensor)

    accident_detected, accident_confidence = (
        detect_accident(sensor)
    )

    abnormal_detected, abnormal_confidence = (
        detect_abnormal_activity(sensor)
    )

    fall_confidence = _normalize_confidence(
        fall_confidence
    )

    accident_confidence = _normalize_confidence(
        accident_confidence
    )

    abnormal_confidence = _normalize_confidence(
        abnormal_confidence
    )

    candidates = []

    if accident_detected:
        candidates.append(
            (
                accident_confidence,
                EVENT_PRIORITY["accident"],
                "accident",
            )
        )

    if fall_detected:
        candidates.append(
            (
                fall_confidence,
                EVENT_PRIORITY["fall"],
                "fall",
            )
        )

    if abnormal_detected:
        candidates.append(
            (
                abnormal_confidence,
                EVENT_PRIORITY["abnormal_activity"],
                "abnormal_activity",
            )
        )

    if not candidates:
        return AIInferenceResult(
            event_type="unknown",
            confidence=0.0,
            severity=0.0,
            fall_detected=False,
            accident_detected=False,
            abnormal_activity_detected=False,
        )

    selected_candidate = max(
        candidates,
        key=lambda candidate: (
            candidate[0],
            candidate[1],
        ),
    )

    selected_confidence = selected_candidate[0]
    selected_event = selected_candidate[2]

    severity = 0.0

    if selected_event == "accident":
        severity = _normalize_confidence(
            calculate_accident_severity(sensor)
        )

    return AIInferenceResult(
        event_type=selected_event,
        confidence=round(selected_confidence, 2),
        severity=round(severity, 2),
        fall_detected=bool(fall_detected),
        accident_detected=bool(accident_detected),
        abnormal_activity_detected=bool(abnormal_detected),
    )
