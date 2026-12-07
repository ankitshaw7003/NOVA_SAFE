import math

import pytest
from pydantic import ValidationError

from app.schemas.sensor import SensorData


def valid_sensor_data():
    return {
        "timestamp": 1730000000.0,
        "acceleration_x": 1.0,
        "acceleration_y": 2.0,
        "acceleration_z": 9.8,
        "gyroscope_x": 0.1,
        "gyroscope_y": 0.2,
        "gyroscope_z": 0.3,
        "gps_speed": 25.0,
        "altitude": 50.0,
        "latitude": 22.5726,
        "longitude": 88.3639,
    }


def test_valid_sensor_data():
    sensor = SensorData(**valid_sensor_data())

    assert sensor.timestamp == 1730000000.0
    assert sensor.gps_speed == 25.0
    assert sensor.latitude == 22.5726
    assert sensor.longitude == 88.3639


@pytest.mark.parametrize(
    "field",
    [
        "timestamp",
        "acceleration_x",
        "acceleration_y",
        "acceleration_z",
        "gyroscope_x",
        "gyroscope_y",
        "gyroscope_z",
        "gps_speed",
        "altitude",
        "latitude",
        "longitude",
    ],
)
@pytest.mark.parametrize(
    "invalid_value",
    [float("nan"), float("inf"), float("-inf")],
)
def test_non_finite_values_rejected(field, invalid_value):
    data = valid_sensor_data()
    data[field] = invalid_value

    with pytest.raises(ValidationError):
        SensorData(**data)


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("gps_speed", -1.0),
        ("latitude", -91.0),
        ("latitude", 91.0),
        ("longitude", -181.0),
        ("longitude", 181.0),
    ],
)
def test_invalid_gps_values_rejected(field, invalid_value):
    data = valid_sensor_data()
    data[field] = invalid_value

    with pytest.raises(ValidationError):
        SensorData(**data)


def test_optional_gps_and_altitude_values():
    data = valid_sensor_data()
    data["latitude"] = None
    data["longitude"] = None
    data["altitude"] = None

    sensor = SensorData(**data)

    assert sensor.latitude is None
    assert sensor.longitude is None
    assert sensor.altitude is None


def test_zero_gps_speed_is_valid():
    data = valid_sensor_data()
    data["gps_speed"] = 0.0

    sensor = SensorData(**data)

    assert sensor.gps_speed == 0.0
