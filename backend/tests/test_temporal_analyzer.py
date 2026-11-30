from types import SimpleNamespace
from unittest.mock import patch

from app.ai.temporal_analyzer import (
    run_temporal_inference,
    _get_longest_consecutive_run,
)
from app.schemas.sensor import SensorData


def make_sensor(timestamp):
    return SensorData(
        timestamp=timestamp,
        acceleration_x=0.0,
        acceleration_y=0.0,
        acceleration_z=0.0,
        gyroscope_x=0.0,
        gyroscope_y=0.0,
        gyroscope_z=0.0,
        gps_speed=0.0,
    )


def test_majority_event_and_average_confidence():
    sensors = [
        make_sensor(1),
        make_sensor(2),
        make_sensor(3),
    ]

    mock_results = [
        SimpleNamespace(event_type="accident", confidence=0.90),
        SimpleNamespace(event_type="accident", confidence=0.70),
        SimpleNamespace(event_type="fall", confidence=0.99),
    ]

    with patch(
        "app.ai.temporal_analyzer.run_ai_inference",
        side_effect=mock_results,
    ):
        result = run_temporal_inference(sensors)

    assert result.event_type == "accident"
    assert result.confidence == 0.80
    assert result.confirmed is False
    assert result.samples_analyzed == 3


def test_confirmation_when_all_readings_match():
    sensors = [
        make_sensor(1),
        make_sensor(2),
        make_sensor(3),
    ]

    mock_results = [
        SimpleNamespace(event_type="accident", confidence=0.90),
        SimpleNamespace(event_type="accident", confidence=0.70),
        SimpleNamespace(event_type="accident", confidence=0.80),
    ]

    with patch(
        "app.ai.temporal_analyzer.run_ai_inference",
        side_effect=mock_results,
    ):
        result = run_temporal_inference(sensors)

    assert result.event_type == "accident"
    assert result.confidence == 0.80
    assert result.confirmed is True
    assert result.samples_analyzed == 3


def test_empty_sensor_window():
    result = run_temporal_inference([])

    assert result.event_type == "unknown"
    assert result.confidence == 0.0
    assert result.confirmed is False
    assert result.samples_analyzed == 0


def test_equal_event_counts_use_confidence():
    sensors = [
        make_sensor(1),
        make_sensor(2),
        make_sensor(3),
        make_sensor(4),
    ]

    mock_results = [
        SimpleNamespace(event_type="accident", confidence=0.40),
        SimpleNamespace(event_type="accident", confidence=0.60),
        SimpleNamespace(event_type="fall", confidence=0.80),
        SimpleNamespace(event_type="fall", confidence=0.80),
    ]

    with patch(
        "app.ai.temporal_analyzer.run_ai_inference",
        side_effect=mock_results,
    ):
        result = run_temporal_inference(sensors)

    assert result.event_type == "fall"
    assert result.confidence == 0.80
    assert result.confirmed is False


def test_longest_consecutive_event_run():
    event_sequence = [
        "accident",
        "fall",
        "accident",
        "accident",
        "accident",
        "unknown",
    ]

    result = _get_longest_consecutive_run(
        event_sequence,
        "accident",
    )

    assert result == 3


def test_consecutive_event_run_resets_after_other_event():
    event_sequence = [
        "accident",
        "accident",
        "fall",
        "accident",
        "unknown",
        "accident",
    ]

    result = _get_longest_consecutive_run(
        event_sequence,
        "accident",
    )

    assert result == 2


def test_weighted_support_can_select_fewer_high_confidence_events():
    sensors = [
        make_sensor(1),
        make_sensor(2),
        make_sensor(3),
        make_sensor(4),
        make_sensor(5),
    ]

    mock_results = [
        SimpleNamespace(event_type="accident", confidence=0.99),
        SimpleNamespace(event_type="accident", confidence=0.99),
        SimpleNamespace(event_type="fall", confidence=0.60),
        SimpleNamespace(event_type="fall", confidence=0.60),
        SimpleNamespace(event_type="fall", confidence=0.60),
    ]

    with patch(
        "app.ai.temporal_analyzer.run_ai_inference",
        side_effect=mock_results,
    ):
        result = run_temporal_inference(sensors)

    assert result.event_type == "accident"
    assert result.confidence == 0.99
    assert result.confirmed is False
    assert result.samples_analyzed == 5


def test_weighted_support_uses_all_sensor_readings():
    sensors = [
        make_sensor(1),
        make_sensor(2),
        make_sensor(3),
    ]

    mock_results = [
        SimpleNamespace(event_type="accident", confidence=0.90),
        SimpleNamespace(event_type="unknown", confidence=0.0),
        SimpleNamespace(event_type="fall", confidence=0.60),
    ]

    with patch(
        "app.ai.temporal_analyzer.run_ai_inference",
        side_effect=mock_results,
    ):
        result = run_temporal_inference(sensors)

    assert result.event_type == "accident"
    assert result.confidence == 0.90
    assert result.confirmed is False
    assert result.samples_analyzed == 3
