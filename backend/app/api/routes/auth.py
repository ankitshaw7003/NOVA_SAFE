from fastapi import APIRouter

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


@router.get("/status")
def authentication_status():
    return {
        "success": True,
        "message": "NOVA SAFE authentication service is ready",
    }

