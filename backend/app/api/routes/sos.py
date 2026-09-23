from fastapi import APIRouter

from backend.app.schemas.sos import SOSRequest, SOSResponse
from backend.app.services.sos_service import process_sos


router = APIRouter(
    prefix="/sos",
    tags=["SOS"],
)


@router.get("/status")
def sos_status():
    return {
        "success": True,
        "message": "NOVA SAFE SOS service is ready",
    }


@router.post("/assess", response_model=SOSResponse)
def assess_sos(request: SOSRequest):
    return process_sos(request)

