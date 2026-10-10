from fastapi import Depends, FastAPI

from backend.app.api.routes import auth, locations, sos, ai
from backend.app.core import config
from backend.app.dependencies.auth import get_current_user


app = FastAPI(
    title=config.settings.APP_NAME,
    description="AI-powered human safety and emergency response backend",
    version=config.settings.APP_VERSION,
    debug=config.settings.DEBUG,
)


app.include_router(
    auth.router,
    prefix=config.settings.API_PREFIX,
)

app.include_router(
    sos.router,
    prefix=config.settings.API_PREFIX,
)

app.include_router(
    locations.router,
    prefix=config.settings.API_PREFIX,
)

app.include_router(
    ai.router,
    prefix=config.settings.API_PREFIX,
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
        "service": config.settings.APP_NAME,
        "version": config.settings.APP_VERSION,
    }


@app.get("/api/test-auth")
def test_auth(
    current_user: str = Depends(get_current_user),
):
    return {
        "success": True,
        "message": "Authentication successful",
        "user": current_user,
    }
