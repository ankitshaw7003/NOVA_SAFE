from typing import Annotated

from fastapi import Depends, FastAPI

from app.api.routes import (
    ai,
    auth,
    emergency_alert_dispatches,
    emergency_contacts,
    emergency_events,
    locations,
    sos,
    user_devices,
)
from app.core import config
from app.dependencies.auth import get_current_user
from app.models.user import User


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
    emergency_contacts.router,
    prefix=config.settings.API_PREFIX,
)

app.include_router(
    emergency_events.router,
    prefix=config.settings.API_PREFIX,
)

app.include_router(
    emergency_alert_dispatches.router,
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

app.include_router(
    user_devices.router,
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
    current_user: Annotated[User, Depends(get_current_user)],
):
    return {
        "success": True,
        "message": "Authentication successful",
        "user": {
            "id": current_user.id,
            "name": current_user.name,
            "email": current_user.email,
        },
    }
