from fastapi import APIRouter

from backend.app.ai.inference_service import run_ai_inference
from backend.app.ai.temporal_analyzer import run_temporal_inference
from backend.app.schemas.sensor import SensorData


router = APIRouter(
    prefix="/ai",
    tags=["AI"],
)


@router.get("/status")
def ai_status():
    return {
        "success": True,
        "message": "NOVA SAFE AI service is ready",
    }


@router.post("/inference")
def ai_inference(sensor: SensorData):
    result = run_ai_inference(sensor)

    return {
        "success": True,
        "event_type": result.event_type,
        "confidence": result.confidence,
        "severity": result.severity,
        "fall_detected": result.fall_detected,
        "accident_detected": result.accident_detected,
        "abnormal_activity_detected": (
            result.abnormal_activity_detected
        ),
    }


@router.post("/temporal-inference")
def temporal_ai_inference(
    sensors: list[SensorData],
):
    result = run_temporal_inference(sensors)

    return {
        "success": True,
        "event_type": result.event_type,
        "confidence": result.confidence,
        "confirmed": result.confirmed,
        "samples_analyzed": result.samples_analyzed,
    }
