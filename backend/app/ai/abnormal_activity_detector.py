import math

from backend.app.schemas.sensor import SensorData


def calculate_acceleration_magnitude(
    sensor: SensorData,
) -> float:
    return math.sqrt(
        sensor.acceleration_x ** 2
        + sensor.acceleration_y ** 2
        + sensor.acceleration_z ** 2
    )


def calculate_rotation_magnitude(
    sensor: SensorData,
) -> float:
    return math.sqrt(
        sensor.gyroscope_x ** 2
        + sensor.gyroscope_y ** 2
        + sensor.gyroscope_z ** 2
    )


def detect_abnormal_activity(
    sensor: SensorData,
) -> tuple[bool, float]:
    acceleration = calculate_acceleration_magnitude(
        sensor
    )

    rotation = calculate_rotation_magnitude(
        sensor
    )

    if (
        acceleration >= 14.0
        and rotation >= 4.0
    ):
        confidence = min(
            1.0,
            (acceleration / 20.0) * 0.5
            + (rotation / 10.0) * 0.5,
        )

        return True, round(confidence, 2)

    if rotation >= 7.0:
        confidence = min(
            1.0,
            rotation / 10.0,
        )

        return True, round(confidence, 2)

    if acceleration >= 16.0:
        confidence = min(
            1.0,
            acceleration / 20.0,
        )

        return True, round(confidence, 2)

    return False, 0.0
