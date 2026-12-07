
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
from app.schemas.emergency_alert_dispatch import (
    EmergencyAlertDispatchHistoryResponse,
)
from app.services.alert_dispatch_persistence_service import (
    list_event_dispatches,
)


router = APIRouter(
    prefix="/emergency-events",
    tags=["Emergency Alert Dispatches"],
)


DatabaseSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get(
    "/{event_id}/dispatches",
    response_model=EmergencyAlertDispatchHistoryResponse,
)
def get_emergency_event_dispatch_history(
    event_id: int,
    db: DatabaseSession,
    current_user: CurrentUser,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    dispatches, total = list_event_dispatches(
        db=db,
        user_id=current_user.id,
        emergency_event_id=event_id,
        limit=limit,
        offset=offset,
    )

    # An empty result could mean either no dispatches or an
    # event that does not exist / does not belong to the user.
    # Check ownership separately to avoid leaking other users'
    # event IDs or dispatch history.
    from app.models.emergency_event import EmergencyEventRecord

    event = (
        db.query(EmergencyEventRecord)
        .filter(
            EmergencyEventRecord.id == event_id,
            EmergencyEventRecord.user_id == current_user.id,
        )
        .first()
    )

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Emergency event not found.",
        )

    return {
        "success": True,
        "emergency_event_id": event_id,
        "total": total,
        "dispatches": dispatches,
    }

