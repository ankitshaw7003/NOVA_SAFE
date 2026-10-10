import math

from backend.app.schemas.sensor import SensorData


def calculate_acceleration_magnitude(sensor: SensorData) -> float:
    magnitude = math.sqrt(
        sensor.acceleration_x ** 2
        + sensor.acceleration_y ** 2
        + sensor.acceleration_z ** 2
    )

    return round(magnitude, 2)


def calculate_rotation_magnitude(sensor: SensorData) -> float:
    magnitude = math.sqrt(
        sensor.gyroscope_x ** 2
        + sensor.gyroscope_y ** 2
        + sensor.gyroscope_z ** 2
    )

    return round(magnitude, 2)


def detect_accident(sensor: SensorData) -> tuple[bool, float]:
    acceleration = calculate_acceleration_magnitude(sensor)
    rotation = calculate_rotation_magnitude(sensor)

    if acceleration >= 18.0 and sensor.gps_speed >= 15.0:
        confidence = min(
            1.0,
            (acceleration / 25.0) * 0.6
            + (sensor.gps_speed / 100.0) * 0.4,
        )

        return True, round(confidence, 2)

    if acceleration >= 18.0 and rotation >= 5.0:
        confidence = min(
            1.0,
            (acceleration / 25.0) * 0.6
            + (rotation / 10.0) * 0.4,
        )

        return True, round(confidence, 2)

    if acceleration >= 22.0:
        return True, 0.95

    return False, 0.0


def calculate_accident_severity(sensor: SensorData) -> float:
    acceleration = calculate_acceleration_magnitude(sensor)
    rotation = calculate_rotation_magnitude(sensor)

    acceleration_score = min(
        1.0,
        acceleration / 25.0,
    )

    rotation_score = min(
        1.0,
        rotation / 10.0,
    )

    speed_score = min(
        1.0,
        sensor.gps_speed / 100.0,
    )

    severity = (
        acceleration_score * 0.50
        + rotation_score * 0.15
        + speed_score * 0.35
    )

    return round(severity, 2)
