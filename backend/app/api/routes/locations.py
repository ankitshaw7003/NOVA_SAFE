from fastapi import APIRouter

router = APIRouter(
    prefix="/locations",
    tags=["Locations"],
)


@router.get("/status")
def location_status():
    return {
        "success": True,
        "message": "NOVA SAFE location service is ready",
    }
