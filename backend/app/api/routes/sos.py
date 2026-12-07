from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai.emergency_decision import (
    make_emergency_decision,
)
from app.ai.inference_service import (
    run_ai_inference,
)
from app.ai.temporal_analyzer import (
    run_temporal_inference,
)
from app.db.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.emergency_contact import EmergencyContact
from app.schemas.sensor import SensorData
from app.schemas.sos import SOSRequest, SOSResponse
from app.services.alert_dispatch_service import (
    dispatch_emergency_alerts,
)
from app.services.emergency_alert_service import (
    build_emergency_alerts,
)
from app.services.emergency_contact_crud_service import (
    list_emergency_contacts,
)
from app.services.emergency_event_service import (
    process_emergency_decision,
)
from app.services.emergency_event_persistence_service import (
    persist_emergency_event,
)
from app.services.emergency_response_service import (
    prepare_emergency_response,
)
from app.services.sos_service import process_sos


router = APIRouter(
    prefix="/sos",
    tags=["SOS"],
)


DatabaseSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def get_authenticated_contacts(
    db: Session,
    user_id: int,
) -> list[EmergencyContact]:

    stored_contacts = list_emergency_contacts(
        db=db,
        user_id=user_id,
    )

    return [
        EmergencyContact(
            name=contact.name,
            phone_number=contact.phone_number,
            relationship=contact.relationship,
            priority=contact.priority,
            is_active=contact.is_active,
        )
        for contact in stored_contacts
        if contact.is_active
    ]


def serialize_dispatch_result(result):
    return {
        "dispatch_id": result.dispatch_id,
        "attempt_number": result.attempt_number,
        "recipient_name": result.recipient_name,
        "recipient_phone": result.recipient_phone,
        "channel": result.channel,
        "priority": result.priority,
        "status": result.status,
        "provider": result.provider,
        "message": result.message,
    }


@router.get("/status")
def sos_status():
    return {
        "success": True,
        "message": "NOVA SAFE SOS service is ready",
    }


@router.post(
    "/assess",
    response_model=SOSResponse,
)
def assess_sos(
    request: SOSRequest,
):
    return process_sos(request)


@router.post("/ai-assess")
def ai_assess_sos(
    sensor: SensorData,
    db: DatabaseSession,
    current_user: CurrentUser,
):

    contacts = get_authenticated_contacts(
        db=db,
        user_id=current_user.id,
    )

    ai_result = run_ai_inference(sensor)

    decision = make_emergency_decision(
        event_type=ai_result.event_type,
        confidence=ai_result.confidence,
        severity=ai_result.severity,
        confirmed=False,
    )

    emergency_event = process_emergency_decision(
        decision
    )

    response = {
        "success": True,
        "event_type": decision.event_type,
        "confidence": decision.confidence,
        "severity": decision.severity,
        "confirmed": decision.confirmed,
        "risk_score": decision.risk_score,
        "risk_level": decision.risk_level,
        "emergency_action_required": (
            decision.emergency_action_required
        ),
        "message": decision.message,
        "fall_detected": ai_result.fall_detected,
        "accident_detected": ai_result.accident_detected,
        "abnormal_activity_detected": (
            ai_result.abnormal_activity_detected
        ),
    }

    if emergency_event is not None:

        persisted_event = persist_emergency_event(
            db=db,
            user_id=current_user.id,
            event=emergency_event,
            latitude=sensor.latitude,
            longitude=sensor.longitude,
        )

        emergency_response = prepare_emergency_response(
            decision=decision,
            event=emergency_event,
            latitude=sensor.latitude,
            longitude=sensor.longitude,
        )

        alerts = build_emergency_alerts(
            emergency_response=emergency_response,
            contacts=contacts,
        )

        dispatch_results = dispatch_emergency_alerts(
            alerts=alerts,
            db=db,
            emergency_event_id=persisted_event.id,
        )

        response["emergency_event"] = {
            "id": persisted_event.id,
            "event_type": emergency_event.event_type,
            "confidence": emergency_event.confidence,
            "severity": emergency_event.severity,
            "risk_score": emergency_event.risk_score,
            "risk_level": emergency_event.risk_level,
            "confirmed": emergency_event.confirmed,
            "emergency_action_required": (
                emergency_event.emergency_action_required
            ),
            "created_at": (
                emergency_event.created_at.isoformat()
            ),
        }

        response["emergency_response"] = {
            "event_type": emergency_response.event_type,
            "risk_level": emergency_response.risk_level,
            "confidence": emergency_response.confidence,
            "severity": emergency_response.severity,
            "risk_score": emergency_response.risk_score,
            "confirmed": emergency_response.confirmed,
            "latitude": emergency_response.latitude,
            "longitude": emergency_response.longitude,
            "emergency_action_required": (
                emergency_response.emergency_action_required
            ),
            "alert_message": emergency_response.alert_message,
            "created_at": (
                emergency_response.created_at.isoformat()
            ),
        }

        response["alerts"] = [
            {
                "recipient_type": alert.recipient_type,
                "priority": alert.priority,
                "event_type": alert.event_type,
                "risk_level": alert.risk_level,
                "confidence": alert.confidence,
                "severity": alert.severity,
                "risk_score": alert.risk_score,
                "recipient_name": alert.recipient_name,
                "recipient_phone": alert.recipient_phone,
                "relationship": alert.relationship,
                "latitude": alert.latitude,
                "longitude": alert.longitude,
                "message": alert.message,
            }
            for alert in alerts
        ]

        response["dispatch"] = [
            serialize_dispatch_result(result)
            for result in dispatch_results
        ]

    return response


@router.post("/ai-temporal-assess")
def ai_temporal_assess_sos(
    sensors: list[SensorData],
    db: DatabaseSession,
    current_user: CurrentUser,
):

    contacts = get_authenticated_contacts(
        db=db,
        user_id=current_user.id,
    )

    temporal_result = run_temporal_inference(
        sensors
    )

    if not temporal_result.confirmed:
        return {
            "success": True,
            "event_type": temporal_result.event_type,
            "confidence": temporal_result.confidence,
            "severity": 0.0,
            "confirmed": False,
            "risk_score": 0.0,
            "risk_level": "Safe",
            "emergency_action_required": False,
            "message": (
                "Emergency pattern not "
                "temporally confirmed."
            ),
            "samples_analyzed": temporal_result.samples_analyzed,
            "alerts": [],
            "dispatch": [],
        }

    inference_results = [
        run_ai_inference(sensor)
        for sensor in sensors
    ]

    matching_results = [
        result
        for result in inference_results
        if result.event_type == temporal_result.event_type
    ]

    severity = 0.0

    if matching_results:
        severity = max(
            result.severity
            for result in matching_results
        )

    decision = make_emergency_decision(
        event_type=temporal_result.event_type,
        confidence=temporal_result.confidence,
        severity=severity,
        confirmed=temporal_result.confirmed,
    )

    emergency_event = process_emergency_decision(
        decision
    )

    response = {
        "success": True,
        "event_type": decision.event_type,
        "confidence": decision.confidence,
        "severity": decision.severity,
        "confirmed": decision.confirmed,
        "risk_score": decision.risk_score,
        "risk_level": decision.risk_level,
        "message": decision.message,
        "emergency_action_required": (
            decision.emergency_action_required
        ),
        "samples_analyzed": temporal_result.samples_analyzed,
        "alerts": [],
        "dispatch": [],
    }

    if emergency_event is not None:

        latest_sensor = sensors[-1]

        persisted_event = persist_emergency_event(
            db=db,
            user_id=current_user.id,
            event=emergency_event,
            latitude=latest_sensor.latitude,
            longitude=latest_sensor.longitude,
        )

        emergency_response = prepare_emergency_response(
            decision=decision,
            event=emergency_event,
            latitude=latest_sensor.latitude,
            longitude=latest_sensor.longitude,
        )

        alerts = build_emergency_alerts(
            emergency_response=emergency_response,
            contacts=contacts,
        )

        dispatch_results = dispatch_emergency_alerts(
            alerts=alerts,
            db=db,
            emergency_event_id=persisted_event.id,
        )

        response["emergency_event"] = {
            "id": persisted_event.id,
            "event_type": emergency_event.event_type,
            "confidence": emergency_event.confidence,
            "severity": emergency_event.severity,
            "risk_score": emergency_event.risk_score,
            "risk_level": emergency_event.risk_level,
            "confirmed": emergency_event.confirmed,
            "emergency_action_required": (
                emergency_event.emergency_action_required
            ),
            "created_at": (
                emergency_event.created_at.isoformat()
            ),
        }

        response["emergency_response"] = {
            "event_type": emergency_response.event_type,
            "risk_level": emergency_response.risk_level,
            "confidence": emergency_response.confidence,
            "severity": emergency_response.severity,
            "risk_score": emergency_response.risk_score,
            "confirmed": emergency_response.confirmed,
            "latitude": emergency_response.latitude,
            "longitude": emergency_response.longitude,
            "emergency_action_required": (
                emergency_response.emergency_action_required
            ),
            "alert_message": emergency_response.alert_message,
            "created_at": (
                emergency_response.created_at.isoformat()
            ),
        }

        response["alerts"] = [
            {
                "recipient_type": alert.recipient_type,
                "priority": alert.priority,
                "event_type": alert.event_type,
                "risk_level": alert.risk_level,
                "confidence": alert.confidence,
                "severity": alert.severity,
                "risk_score": alert.risk_score,
                "recipient_name": alert.recipient_name,
                "recipient_phone": alert.recipient_phone,
                "relationship": alert.relationship,
                "latitude": alert.latitude,
                "longitude": alert.longitude,
                "message": alert.message,
            }
            for alert in alerts
        ]

        response["dispatch"] = [
            serialize_dispatch_result(result)
            for result in dispatch_results
        ]

    return response
