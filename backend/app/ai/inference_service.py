from dataclasses import dataclass

from backend.app.ai.accident_detector import (
    calculate_accident_severity,
    detect_accident,
)
from backend.app.ai.abnormal_activity_detector import (
    detect_abnormal_activity,
)
from backend.app.ai.fall_detector import detect_fall
from backend.app.schemas.sensor import SensorData


@dataclass
class AIInferenceResult:
    event_type: str
    confidence: float
    severity: float
    fall_detected: bool
    accident_detected: bool
    abnormal_activity_detected: bool


def run_ai_inference(
    sensor: SensorData,
) -> AIInferenceResult:
    fall_detected, fall_confidence = detect_fall(
        sensor
    )

    accident_detected, accident_confidence = (
        detect_accident(sensor)
    )

    abnormal_detected, abnormal_confidence = (
        detect_abnormal_activity(sensor)
    )

    accident_severity = 0.0

    if accident_detected:
        accident_severity = (
            calculate_accident_severity(sensor)
        )

    if accident_detected:
        return AIInferenceResult(
            event_type="accident",
            confidence=round(
                accident_confidence,
                2,
            ),
            severity=round(
                accident_severity,
                2,
            ),
            fall_detected=fall_detected,
            accident_detected=accident_detected,
            abnormal_activity_detected=abnormal_detected,
        )

    if fall_detected:
        return AIInferenceResult(
            event_type="fall",
            confidence=round(
                fall_confidence,
                2,
            ),
            severity=0.0,
            fall_detected=fall_detected,
            accident_detected=accident_detected,
            abnormal_activity_detected=abnormal_detected,
        )

    if abnormal_detected:
        return AIInferenceResult(
            event_type="abnormal_activity",
            confidence=round(
                abnormal_confidence,
                2,
            ),
            severity=0.0,
            fall_detected=fall_detected,
            accident_detected=accident_detected,
            abnormal_activity_detected=abnormal_detected,
        )

    return AIInferenceResult(
        event_type="unknown",
        confidence=0.0,
        severity=0.0,
        fall_detected=False,
        accident_detected=False,
        abnormal_activity_detected=False,
    )
