import math

from backend.app.schemas.sensor import SensorData


def calculate_acceleration_magnitude(
    sensor: SensorData,
) -> float:
    magnitude = math.sqrt(
        sensor.acceleration_x ** 2
        + sensor.acceleration_y ** 2
        + sensor.acceleration_z ** 2
    )

    return round(magnitude, 2)


def detect_fall(
    sensor: SensorData,
) -> tuple[bool, float]:
    acceleration = calculate_acceleration_magnitude(
        sensor
    )

    if acceleration >= 15.0:
        confidence = min(
            1.0,
            acceleration / 20.0,
        )

        return True, round(confidence, 2)

    if acceleration >= 12.0:
        return True, 0.60

    return False, 0.0
