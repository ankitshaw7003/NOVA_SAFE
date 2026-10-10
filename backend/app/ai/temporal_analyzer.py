from dataclasses import dataclass

from backend.app.ai.inference_service import (
    run_ai_inference,
)
from backend.app.schemas.sensor import SensorData


@dataclass
class TemporalAIResult:
    event_type: str
    confidence: float
    confirmed: bool
    samples_analyzed: int


def run_temporal_inference(
    sensor_window: list[SensorData],
) -> TemporalAIResult:

    if not sensor_window:
        return TemporalAIResult(
            event_type="unknown",
            confidence=0.0,
            confirmed=False,
            samples_analyzed=0,
        )

    results = [
        run_ai_inference(sensor)
        for sensor in sensor_window
    ]

    event_counts: dict[str, int] = {}

    for result in results:
        if result.event_type == "unknown":
            continue

        event_counts[result.event_type] = (
            event_counts.get(result.event_type, 0) + 1
        )

    if not event_counts:
        return TemporalAIResult(
            event_type="unknown",
            confidence=0.0,
            confirmed=False,
            samples_analyzed=len(sensor_window),
        )

    strongest_event = max(
        event_counts,
        key=event_counts.get,
    )

    event_count = event_counts[strongest_event]

    matching_results = [
        result
        for result in results
        if result.event_type == strongest_event
    ]

    highest_confidence = max(
        result.confidence
        for result in matching_results
    )

    confirmation_ratio = (
        event_count / len(sensor_window)
    )

    confirmed = (
        len(sensor_window) >= 3
        and confirmation_ratio >= 0.67
    )

    return TemporalAIResult(
        event_type=strongest_event,
        confidence=round(
            highest_confidence,
            2,
        ),
        confirmed=confirmed,
        samples_analyzed=len(sensor_window),
    )
