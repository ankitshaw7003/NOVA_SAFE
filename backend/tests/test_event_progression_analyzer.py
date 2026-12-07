import math

import pytest

from app.ai.event_progression_analyzer import (
    DEFAULT_MIN_CONFIDENCE,
    analyze_event_progression,
)


def test_empty_events_return_no_progression():
    result = analyze_event_progression([])

    assert result.detected is False
    assert result.progression == "none"
    assert result.events == ()
    assert result.samples_analyzed == 0
    assert result.event_confidences == ()


def test_abnormal_activity_followed_by_fall():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"]
    )

    assert result.detected is True
    assert result.progression == "possible_deterioration"


def test_fall_followed_by_accident():
    result = analyze_event_progression(
        ["fall", "accident"]
    )

    assert result.detected is True
    assert result.progression == "possible_impact_progression"


def test_multi_stage_progression_prefers_longest_pattern():
    result = analyze_event_progression(
        ["abnormal_activity", "fall", "accident"]
    )

    assert result.detected is True
    assert result.progression == "multi_stage_progression"


def test_repeated_accident_detection():
    result = analyze_event_progression(
        ["accident", "accident"]
    )

    assert result.detected is True
    assert result.progression == "repeated_accident_detection"


def test_unknown_interrupts_progression():
    result = analyze_event_progression(
        ["abnormal_activity", "unknown", "fall"]
    )

    assert result.detected is False
    assert result.progression == "none"


def test_unrelated_events_do_not_create_progression():
    result = analyze_event_progression(
        ["fall", "abnormal_activity"]
    )

    assert result.detected is False


def test_progression_can_be_found_inside_longer_sequence():
    result = analyze_event_progression(
        ["unknown", "abnormal_activity", "fall", "unknown"]
    )

    assert result.detected is True
    assert result.progression == "possible_deterioration"
    assert result.samples_analyzed == 4


def test_event_names_are_normalized():
    result = analyze_event_progression(
        [" ABNORMAL_ACTIVITY ", "FALL"]
    )

    assert result.detected is True
    assert result.progression == "possible_deterioration"


def test_non_string_event_is_treated_as_unknown():
    result = analyze_event_progression(
        ["abnormal_activity", None, "fall"]
    )

    assert result.detected is False
    assert result.events == (
        "abnormal_activity",
        "unknown",
        "fall",
    )


def test_high_confidence_events_allow_progression():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"],
        confidences=[0.90, 0.85],
    )

    assert result.detected is True
    assert result.progression == "possible_deterioration"
    assert result.event_confidences == (0.90, 0.85)


def test_low_confidence_event_interrupts_progression():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"],
        confidences=[0.90, 0.40],
    )

    assert result.detected is False
    assert result.progression == "none"


def test_confidence_at_threshold_is_accepted():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"],
        confidences=[
            DEFAULT_MIN_CONFIDENCE,
            DEFAULT_MIN_CONFIDENCE,
        ],
    )

    assert result.detected is True


def test_custom_confidence_threshold():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"],
        confidences=[0.75, 0.75],
        min_confidence=0.70,
    )

    assert result.detected is True


def test_custom_threshold_can_reject_progression():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"],
        confidences=[0.75, 0.75],
        min_confidence=0.80,
    )

    assert result.detected is False


@pytest.mark.parametrize(
    "invalid_confidence",
    [None, "invalid", float("nan"), float("inf"), -float("inf"), True],
)
def test_invalid_confidence_interrupts_progression(
    invalid_confidence,
):
    result = analyze_event_progression(
        ["abnormal_activity", "fall"],
        confidences=[0.90, invalid_confidence],
    )

    assert result.detected is False
    assert result.event_confidences[1] == 0.0


def test_confidence_values_are_clamped():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"],
        confidences=[1.5, -0.5],
    )

    assert result.event_confidences == (1.0, 0.0)
    assert result.detected is False


def test_confidence_count_must_match_event_count():
    with pytest.raises(ValueError):
        analyze_event_progression(
            ["abnormal_activity", "fall"],
            confidences=[0.90],
        )


@pytest.mark.parametrize(
    "threshold",
    [-0.1, 1.1, float("nan"), float("inf")],
)
def test_invalid_threshold_raises_value_error(threshold):
    with pytest.raises(ValueError):
        analyze_event_progression(
            ["abnormal_activity", "fall"],
            min_confidence=threshold,
        )


def test_legacy_event_only_call_remains_compatible():
    result = analyze_event_progression(
        ["abnormal_activity", "fall"]
    )

    assert result.detected is True
    assert result.event_confidences == (1.0, 1.0)
