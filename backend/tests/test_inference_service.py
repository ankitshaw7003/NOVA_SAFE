from unittest.mock import patch

from app.ai.inference_service import run_ai_inference
from app.schemas.sensor import SensorData


def make_sensor():
    return SensorData(
        timestamp=1730000000.0,
        acceleration_x=1.0,
        acceleration_y=2.0,
        acceleration_z=9.8,
        gyroscope_x=0.1,
        gyroscope_y=0.2,
        gyroscope_z=0.3,
        gps_speed=25.0,
    )


def test_highest_confidence_candidate_wins():
    sensor = make_sensor()

    with (
        patch(
            "app.ai.inference_service.detect_fall",
            return_value=(True, 0.95),
        ),
        patch(
            "app.ai.inference_service.detect_accident",
            return_value=(True, 0.70),
        ),
        patch(
            "app.ai.inference_service.detect_abnormal_activity",
            return_value=(True, 0.60),
        ),
    ):
        result = run_ai_inference(sensor)

    assert result.event_type == "fall"
    assert result.confidence == 0.95
    assert result.fall_detected is True
    assert result.accident_detected is True
    assert result.abnormal_activity_detected is True
    assert result.severity == 0.0


def test_accident_wins_when_its_confidence_is_highest():
    sensor = make_sensor()

    with (
        patch(
            "app.ai.inference_service.detect_fall",
            return_value=(True, 0.70),
        ),
        patch(
            "app.ai.inference_service.detect_accident",
            return_value=(True, 0.95),
        ),
        patch(
            "app.ai.inference_service.detect_abnormal_activity",
            return_value=(False, 0.0),
        ),
        patch(
            "app.ai.inference_service.calculate_accident_severity",
            return_value=0.80,
        ),
    ):
        result = run_ai_inference(sensor)

    assert result.event_type == "accident"
    assert result.confidence == 0.95
    assert result.severity == 0.80
    assert result.fall_detected is True
    assert result.accident_detected is True
    assert result.abnormal_activity_detected is False


def test_abnormal_activity_can_win():
    sensor = make_sensor()

    with (
        patch(
            "app.ai.inference_service.detect_fall",
            return_value=(True, 0.60),
        ),
        patch(
            "app.ai.inference_service.detect_accident",
            return_value=(True, 0.50),
        ),
        patch(
            "app.ai.inference_service.detect_abnormal_activity",
            return_value=(True, 0.90),
        ),
    ):
        result = run_ai_inference(sensor)

    assert result.event_type == "abnormal_activity"
    assert result.confidence == 0.90
    assert result.severity == 0.0


def test_accident_wins_exact_confidence_tie():
    sensor = make_sensor()

    with (
        patch(
            "app.ai.inference_service.detect_fall",
            return_value=(True, 0.80),
        ),
        patch(
            "app.ai.inference_service.detect_accident",
            return_value=(True, 0.80),
        ),
        patch(
            "app.ai.inference_service.detect_abnormal_activity",
            return_value=(False, 0.0),
        ),
        patch(
            "app.ai.inference_service.calculate_accident_severity",
            return_value=0.50,
        ),
    ):
        result = run_ai_inference(sensor)

    assert result.event_type == "accident"


def test_no_detection_returns_unknown():
    sensor = make_sensor()

    with (
        patch(
            "app.ai.inference_service.detect_fall",
            return_value=(False, 0.0),
        ),
        patch(
            "app.ai.inference_service.detect_accident",
            return_value=(False, 0.0),
        ),
        patch(
            "app.ai.inference_service.detect_abnormal_activity",
            return_value=(False, 0.0),
        ),
    ):
        result = run_ai_inference(sensor)

    assert result.event_type == "unknown"
    assert result.confidence == 0.0
    assert result.severity == 0.0
    assert result.fall_detected is False
    assert result.accident_detected is False
    assert result.abnormal_activity_detected is False


def test_non_finite_detector_confidence_is_rejected():
    sensor = make_sensor()

    with (
        patch(
            "app.ai.inference_service.detect_fall",
            return_value=(True, float("nan")),
        ),
        patch(
            "app.ai.inference_service.detect_accident",
            return_value=(False, 0.0),
        ),
        patch(
            "app.ai.inference_service.detect_abnormal_activity",
            return_value=(False, 0.0),
        ),
    ):
        try:
            run_ai_inference(sensor)
        except ValueError:
            pass
        else:
            raise AssertionError(
                "Non-finite confidence should be rejected"
            )
