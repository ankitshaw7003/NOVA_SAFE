from pydantic import BaseModel, Field


class SensorData(BaseModel):
    timestamp: float = Field(
        ...,
        description="Sensor reading timestamp",
    )

    acceleration_x: float = Field(
        ...,
        description="Acceleration on X axis in m/s²",
    )

    acceleration_y: float = Field(
        ...,
        description="Acceleration on Y axis in m/s²",
    )

    acceleration_z: float = Field(
        ...,
        description="Acceleration on Z axis in m/s²",
    )

    gyroscope_x: float = Field(
        ...,
        description="Angular velocity on X axis",
    )

    gyroscope_y: float = Field(
        ...,
        description="Angular velocity on Y axis",
    )

    gyroscope_z: float = Field(
        ...,
        description="Angular velocity on Z axis",
    )

    gps_speed: float = Field(
        default=0.0,
        ge=0.0,
        description="Current GPS speed in km/h",
    )

    altitude: float | None = Field(
        default=None,
        description="Current altitude in meters",
    )

    latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Current GPS latitude",
    )

    longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Current GPS longitude",
    )
