import math
from dataclasses import dataclass

from app.ai.inference_service import run_ai_inference
from app.schemas.sensor import SensorData


@dataclass
class TemporalAIResult:
    event_type: str
    confidence: float
    confirmed: bool
    samples_analyzed: int


def _normalize_confidence(value: float) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return 0.0

    if not math.isfinite(confidence):
        return 0.0

    return max(0.0, min(1.0, confidence))


def _get_longest_consecutive_run(
    event_types: list[str],
    target_event: str,
) -> int:
    longest_run = 0
    current_run = 0

    for event_type in event_types:
        if event_type == target_event:
            current_run += 1
            longest_run = max(longest_run, current_run)
        else:
            current_run = 0

    return longest_run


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

    event_statistics: dict[str, dict[str, float]] = {}
    event_sequence: list[str] = []

    total_samples = len(sensor_window)

    for result in results:
        event_type = result.event_type
        confidence = _normalize_confidence(result.confidence)

        event_sequence.append(event_type)

        if event_type == "unknown":
            continue

        if event_type not in event_statistics:
            event_statistics[event_type] = {
                "count": 0,
                "confidence_total": 0.0,
            }

        event_statistics[event_type]["count"] += 1
        event_statistics[event_type]["confidence_total"] += confidence

    if not event_statistics:
        return TemporalAIResult(
            event_type="unknown",
            confidence=0.0,
            confirmed=False,
            samples_analyzed=total_samples,
        )

    candidates = []

    for event_type, statistics in event_statistics.items():
        count = int(statistics["count"])

        confidence_total = statistics["confidence_total"]

        average_confidence = confidence_total / count

        weighted_support = confidence_total / total_samples

        candidates.append(
            (
                weighted_support,
                count,
                average_confidence,
                event_type,
            )
        )

    strongest_candidate = max(
        candidates,
        key=lambda candidate: (
            candidate[0],
            candidate[1],
            candidate[2],
            candidate[3],
        ),
    )

    event_count = strongest_candidate[1]
    average_confidence = strongest_candidate[2]
    strongest_event = strongest_candidate[3]

    confirmation_ratio = event_count / total_samples

    consecutive_count = _get_longest_consecutive_run(
        event_sequence,
        strongest_event,
    )

    enough_samples = total_samples >= 3
    sufficient_majority = confirmation_ratio >= 0.67
    persistent_event = consecutive_count >= 2

    confirmed = (
        enough_samples
        and sufficient_majority
        and persistent_event
    )

    return TemporalAIResult(
        event_type=strongest_event,
        confidence=round(average_confidence, 2),
        confirmed=confirmed,
        samples_analyzed=total_samples,
    )
