from fastapi import APIRouter
from backend.app.core.security import create_access_token

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


@router.post("/token")
def generate_test_token():
    token = create_access_token("nova-test-user")
    return {
        "access_token": token,
        "token_type": "bearer"
    }


@router.get("/status")
def authentication_status():
    return {
        "success": True,
        "message": "NOVA SAFE authentication service is ready",
    }
