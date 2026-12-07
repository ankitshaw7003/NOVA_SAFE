from datetime import datetime, timedelta, timezone

import pytest

from app.ai.event_progression_history import (
    DEFAULT_HISTORY_LIMIT,
    EventProgressionHistory,
)


BASE_TIME = datetime(
    2026, 11, 30, 10, 0, tzinfo=timezone.utc
)


def test_history_starts_empty():
    history = EventProgressionHistory()

    result = history.analyze()

    assert history.records == ()
    assert result.detected is False
    assert result.progression == "none"
    assert result.samples_analyzed == 0
    assert result.progression_started_at is None
    assert result.progression_ended_at is None


def test_history_persists_events_across_windows():
    history = EventProgressionHistory()

    history.add_event(
        "abnormal_activity",
        0.90,
        BASE_TIME,
    )

    # Simulates a later sensor window.
    history.add_event(
        "fall",
        0.85,
        BASE_TIME + timedelta(seconds=5),
    )

    result = history.analyze()

    assert result.detected is True
    assert result.progression == "possible_deterioration"
    assert result.samples_analyzed == 2


def test_progression_start_and_end_timestamps():
    history = EventProgressionHistory()

    first_time = BASE_TIME
    second_time = BASE_TIME + timedelta(seconds=5)

    history.add_event("abnormal_activity", 0.90, first_time)
    history.add_event("fall", 0.85, second_time)

    result = history.analyze()

    assert result.progression_started_at == first_time
    assert result.progression_ended_at == second_time


def test_confidence_threshold_is_respected():
    history = EventProgressionHistory()

    history.add_event("abnormal_activity", 0.90, BASE_TIME)
    history.add_event(
        "fall",
        0.40,
        BASE_TIME + timedelta(seconds=1),
    )

    result = history.analyze()

    assert result.detected is False
    assert result.progression_started_at is None
    assert result.progression_ended_at is None


def test_unknown_event_interrupts_progression():
    history = EventProgressionHistory()

    history.add_event("abnormal_activity", 0.90, BASE_TIME)
    history.add_event(
        "unknown",
        0.95,
        BASE_TIME + timedelta(seconds=1),
    )
    history.add_event(
        "fall",
        0.90,
        BASE_TIME + timedelta(seconds=2),
    )

    result = history.analyze()

    assert result.detected is False


def test_history_limit_discards_oldest_records():
    history = EventProgressionHistory(history_limit=2)

    history.add_event("unknown", 0.90, BASE_TIME)
    history.add_event(
        "abnormal_activity",
        0.90,
        BASE_TIME + timedelta(seconds=1),
    )
    history.add_event(
        "fall",
        0.90,
        BASE_TIME + timedelta(seconds=2),
    )

    assert len(history.records) == 2
    assert history.records[0].event_type == "abnormal_activity"

    result = history.analyze()

    assert result.detected is True
    assert result.progression == "possible_deterioration"


def test_out_of_order_timestamp_is_rejected():
    history = EventProgressionHistory()

    history.add_event(
        "abnormal_activity",
        0.90,
        BASE_TIME,
    )

    with pytest.raises(ValueError):
        history.add_event(
            "fall",
            0.90,
            BASE_TIME - timedelta(seconds=1),
        )


def test_naive_timestamp_is_rejected():
    history = EventProgressionHistory()

    naive_timestamp = datetime(2026, 11, 30, 10, 0)

    with pytest.raises(ValueError):
        history.add_event(
            "fall",
            0.90,
            naive_timestamp,
        )


def test_non_datetime_timestamp_is_rejected():
    history = EventProgressionHistory()

    with pytest.raises(TypeError):
        history.add_event(
            "fall",
            0.90,
            "2026-11-30T10:00:00Z",
        )


@pytest.mark.parametrize(
    "history_limit",
    [0, -1, 1.5, True],
)
def test_invalid_history_limit_is_rejected(history_limit):
    with pytest.raises(ValueError):
        EventProgressionHistory(
            history_limit=history_limit
        )


def test_default_history_limit():
    history = EventProgressionHistory()

    assert history.history_limit == DEFAULT_HISTORY_LIMIT


def test_clear_removes_all_history():
    history = EventProgressionHistory()

    history.add_event("abnormal_activity", 0.90, BASE_TIME)
    history.add_event(
        "fall",
        0.90,
        BASE_TIME + timedelta(seconds=1),
    )

    history.clear()

    assert history.records == ()
    assert history.analyze().detected is False


def test_equal_timestamps_are_allowed():
    history = EventProgressionHistory()

    history.add_event("abnormal_activity", 0.90, BASE_TIME)
    history.add_event("fall", 0.90, BASE_TIME)

    result = history.analyze()

    assert result.detected is True
    assert result.progression_started_at == BASE_TIME
    assert result.progression_ended_at == BASE_TIME


def test_multi_stage_progression_timestamps():
    history = EventProgressionHistory()

    timestamps = [
        BASE_TIME + timedelta(seconds=index)
        for index in range(3)
    ]

    history.add_event(
        "abnormal_activity", 0.90, timestamps[0]
    )
    history.add_event("fall", 0.90, timestamps[1])
    history.add_event("accident", 0.95, timestamps[2])

    result = history.analyze()

    assert result.detected is True
    assert result.progression == "multi_stage_progression"
    assert result.progression_started_at == timestamps[0]
    assert result.progression_ended_at == timestamps[2]
