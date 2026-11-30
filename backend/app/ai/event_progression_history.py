import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime

from app.ai.event_progression_analyzer import (
    DEFAULT_MIN_CONFIDENCE,
    PROGRESSION_PATTERNS,
    analyze_event_progression,
)


DEFAULT_HISTORY_LIMIT = 100


@dataclass(frozen=True)
class EventRecord:
    event_type: str
    confidence: float
    timestamp: datetime


@dataclass(frozen=True)
class ProgressionHistoryResult:
    progression: str
    detected: bool
    events: tuple[str, ...]
    event_confidences: tuple[float, ...]
    samples_analyzed: int
    progression_started_at: datetime | None
    progression_ended_at: datetime | None


class EventProgressionHistory:
    def __init__(
        self,
        history_limit: int = DEFAULT_HISTORY_LIMIT,
    ) -> None:
        if (
            isinstance(history_limit, bool)
            or not isinstance(history_limit, int)
            or history_limit < 1
        ):
            raise ValueError(
                "history_limit must be a positive integer"
            )

        self.history_limit = history_limit
        self._records: deque[EventRecord] = deque(
            maxlen=history_limit
        )

    @property
    def records(self) -> tuple[EventRecord, ...]:
        return tuple(self._records)

    def add_event(
        self,
        event_type: str,
        confidence: float,
        timestamp: datetime,
    ) -> EventRecord:
        if not isinstance(timestamp, datetime):
            raise TypeError("timestamp must be a datetime object")

        if (
            timestamp.tzinfo is None
            or timestamp.utcoffset() is None
        ):
            raise ValueError(
                "timestamp must be timezone-aware"
            )

        if self._records and timestamp < self._records[-1].timestamp:
            raise ValueError(
                "timestamp cannot be earlier than the previous event"
            )

        normalized_event = (
            event_type.strip().lower()
            if isinstance(event_type, str)
            else "unknown"
        )

        if not normalized_event:
            normalized_event = "unknown"

        if isinstance(confidence, bool):
            normalized_confidence = 0.0
        else:
            try:
                normalized_confidence = float(confidence)
            except (TypeError, ValueError, OverflowError):
                normalized_confidence = 0.0

        if not math.isfinite(normalized_confidence):
            normalized_confidence = 0.0

        normalized_confidence = max(
            0.0,
            min(1.0, normalized_confidence),
        )

        record = EventRecord(
            event_type=normalized_event,
            confidence=normalized_confidence,
            timestamp=timestamp,
        )

        self._records.append(record)
        return record

    def analyze(
        self,
        min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    ) -> ProgressionHistoryResult:
        records = tuple(self._records)

        events = [record.event_type for record in records]
        confidences = [
            record.confidence for record in records
        ]

        result = analyze_event_progression(
            events,
            confidences=confidences,
            min_confidence=min_confidence,
        )

        started_at = None
        ended_at = None

        if result.detected:
            matching_pattern = next(
                pattern
                for pattern, label in PROGRESSION_PATTERNS.items()
                if label == result.progression
            )

            pattern_length = len(matching_pattern)

            for start in range(
                len(records) - pattern_length + 1
            ):
                end = start + pattern_length

                observed_events = result.events[start:end]
                observed_confidences = (
                    result.event_confidences[start:end]
                )

                eligible = all(
                    event == expected
                    and confidence >= min_confidence
                    for event, expected, confidence in zip(
                        observed_events,
                        matching_pattern,
                        observed_confidences,
                    )
                )

                if eligible:
                    started_at = records[start].timestamp
                    ended_at = records[end - 1].timestamp
                    break

        return ProgressionHistoryResult(
            progression=result.progression,
            detected=result.detected,
            events=result.events,
            event_confidences=result.event_confidences,
            samples_analyzed=result.samples_analyzed,
            progression_started_at=started_at,
            progression_ended_at=ended_at,
        )

    def clear(self) -> None:
        self._records.clear()
