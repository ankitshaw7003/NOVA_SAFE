from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.emergency_event import (
    EmergencyEventDetailResponse,
    EmergencyEventHistoryResponse,
    EmergencyEventStatusUpdateRequest,
    EmergencyEventStatusUpdateResponse,
)
from app.services.emergency_event_persistence_service import (
    InvalidEmergencyEventTransitionError,
    get_user_emergency_event,
    list_user_emergency_events,
    update_user_emergency_event_status,
)


router = APIRouter(
    prefix="/emergency-events",
    tags=["Emergency Events"],
)


DatabaseSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get(
    "",
    response_model=EmergencyEventHistoryResponse,
)
def get_emergency_history(
    db: DatabaseSession,
    current_user: CurrentUser,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    events, total = list_user_emergency_events(
        db=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )

    return {
        "success": True,
        "total": total,
        "events": events,
    }


@router.get(
    "/{event_id}",
    response_model=EmergencyEventDetailResponse,
)
def get_emergency_history_item(
    event_id: int,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    event = get_user_emergency_event(
        db=db,
        user_id=current_user.id,
        event_id=event_id,
    )

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Emergency event not found.",
        )

    return {
        "success": True,
        "event": event,
    }


@router.patch(
    "/{event_id}/status",
    response_model=EmergencyEventStatusUpdateResponse,
)
def update_emergency_event_status(
    event_id: int,
    request: EmergencyEventStatusUpdateRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        event = update_user_emergency_event_status(
            db=db,
            user_id=current_user.id,
            event_id=event_id,
            new_status=request.status,
        )

    except InvalidEmergencyEventTransitionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Emergency event not found.",
        )

    return {
        "success": True,
        "message": (
            f"Emergency event status updated to {event.status}."
        ),
        "event": event,
    }
