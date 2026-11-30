import math
from dataclasses import dataclass


DEFAULT_MIN_CONFIDENCE = 0.60


@dataclass(frozen=True)
class EventProgressionResult:
    progression: str
    events: tuple[str, ...]
    detected: bool
    samples_analyzed: int
    event_confidences: tuple[float, ...]


PROGRESSION_PATTERNS: dict[tuple[str, ...], str] = {
    ("abnormal_activity", "fall"): "possible_deterioration",
    ("fall", "accident"): "possible_impact_progression",
    (
        "abnormal_activity",
        "fall",
        "accident",
    ): "multi_stage_progression",
    ("accident", "accident"): "repeated_accident_detection",
}


def _normalize_event(event: object) -> str:
    if not isinstance(event, str):
        return "unknown"

    normalized = event.strip().lower()
    return normalized if normalized else "unknown"


def _normalize_confidence(value: object) -> float:
    if isinstance(value, bool):
        return 0.0

    try:
        confidence = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0

    if not math.isfinite(confidence):
        return 0.0

    return max(0.0, min(1.0, confidence))


def analyze_event_progression(
    event_types: list[str],
    confidences: list[float] | None = None,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
) -> EventProgressionResult:

    threshold = _normalize_confidence(min_confidence)

    if (
        isinstance(min_confidence, bool)
        or not math.isfinite(float(min_confidence))
        or not 0.0 <= float(min_confidence) <= 1.0
    ):
        raise ValueError("min_confidence must be between 0.0 and 1.0")

    normalized_events = tuple(
        _normalize_event(event)
        for event in event_types
    )

    if confidences is None:
        # Preserve the behaviour of existing event-only callers.
        normalized_confidences = tuple(
            1.0 for _ in normalized_events
        )
    else:
        if len(confidences) != len(normalized_events):
            raise ValueError(
                "confidences must contain one value per event"
            )

        normalized_confidences = tuple(
            _normalize_confidence(value)
            for value in confidences
        )

    if not normalized_events:
        return EventProgressionResult(
            progression="none",
            events=(),
            detected=False,
            samples_analyzed=0,
            event_confidences=(),
        )

    # Low-confidence events interrupt progression sequences.
    eligible_events = tuple(
        event
        if event != "unknown" and confidence >= threshold
        else "unknown"
        for event, confidence in zip(
            normalized_events,
            normalized_confidences,
        )
    )

    matches: list[tuple[int, str]] = []

    for pattern, label in PROGRESSION_PATTERNS.items():
        pattern_length = len(pattern)

        if len(eligible_events) < pattern_length:
            continue

        for start in range(
            len(eligible_events) - pattern_length + 1
        ):
            observed = eligible_events[
                start:start + pattern_length
            ]

            if observed == pattern:
                matches.append((pattern_length, label))

    # Prefer the longest matching pattern.
    progression = (
        max(matches, key=lambda match: match[0])[1]
        if matches
        else "none"
    )

    return EventProgressionResult(
        progression=progression,
        events=normalized_events,
        detected=progression != "none",
        samples_analyzed=len(normalized_events),
        event_confidences=normalized_confidences,
    )
