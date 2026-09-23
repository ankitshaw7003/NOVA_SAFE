from fastapi import Depends, FastAPI

from backend.app.api.routes import auth, locations, sos
from backend.app.core.config import settings
from backend.app.dependencies.auth import get_current_user


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered human safety and emergency response backend",
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
)


app.include_router(
    auth.router,
    prefix=settings.API_PREFIX,
)

app.include_router(
    sos.router,
    prefix=settings.API_PREFIX,
)

app.include_router(
    locations.router,
    prefix=settings.API_PREFIX,
)


@app.get("/")
def root():
    return {
        "success": True,
        "message": "Welcome to NOVA SAFE Backend",
    }


@app.get("/api/health")
def health_check():
    return {
        "success": True,
        "message": "NOVA SAFE Backend is running",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@app.get("/api/test-auth")
def test_auth(current_user: str = Depends(get_current_user)):
    return {
        "success": True,
        "message": "Authentication successful",
        "user": current_user,
    }
