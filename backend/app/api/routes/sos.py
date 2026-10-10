from fastapi import APIRouter

from backend.app.ai.emergency_decision import (
    make_emergency_decision,
)
from backend.app.ai.inference_service import (
    run_ai_inference,
)
from backend.app.ai.temporal_analyzer import (
    run_temporal_inference,
)
from backend.app.schemas.emergency_contact import (
    EmergencyContact,
)
from backend.app.schemas.sensor import SensorData
from backend.app.schemas.sos import SOSRequest, SOSResponse
from backend.app.services.alert_dispatch_service import (
    dispatch_emergency_alerts,
)
from backend.app.services.emergency_alert_service import (
    build_emergency_alerts,
)
from backend.app.services.emergency_event_service import (
    process_emergency_decision,
)
from backend.app.services.emergency_response_service import (
    prepare_emergency_response,
)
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
    contacts: list[EmergencyContact] | None = None,
):
    ai_result = run_ai_inference(
        sensor
    )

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
        "fall_detected": (
            ai_result.fall_detected
        ),
        "accident_detected": (
            ai_result.accident_detected
        ),
        "abnormal_activity_detected": (
            ai_result.abnormal_activity_detected
        ),
    }

    if emergency_event is not None:
        emergency_response = (
            prepare_emergency_response(
                decision=decision,
                event=emergency_event,
                latitude=sensor.latitude,
                longitude=sensor.longitude,
            )
        )

        alerts = build_emergency_alerts(
            emergency_response=emergency_response,
            contacts=contacts,
        )

        dispatch_results = (
            dispatch_emergency_alerts(
                alerts
            )
        )

        response["emergency_event"] = {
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
            "alert_message": (
                emergency_response.alert_message
            ),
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
            {
                "recipient_name": result.recipient_name,
                "recipient_phone": result.recipient_phone,
                "channel": result.channel,
                "priority": result.priority,
                "status": result.status,
                "message": result.message,
            }
            for result in dispatch_results
        ]

    return response


@router.post("/ai-temporal-assess")
def ai_temporal_assess_sos(
    sensors: list[SensorData],
    contacts: list[EmergencyContact] | None = None,
):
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
            "samples_analyzed": (
                temporal_result.samples_analyzed
            ),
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
        if result.event_type
        == temporal_result.event_type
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
        "samples_analyzed": (
            temporal_result.samples_analyzed
        ),
        "alerts": [],
        "dispatch": [],
    }

    if emergency_event is not None:
        latest_sensor = sensors[-1]

        emergency_response = (
            prepare_emergency_response(
                decision=decision,
                event=emergency_event,
                latitude=latest_sensor.latitude,
                longitude=latest_sensor.longitude,
            )
        )

        alerts = build_emergency_alerts(
            emergency_response=emergency_response,
            contacts=contacts,
        )

        dispatch_results = (
            dispatch_emergency_alerts(
                alerts
            )
        )

        response["emergency_event"] = {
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
            "alert_message": (
                emergency_response.alert_message
            ),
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
            {
                "recipient_name": result.recipient_name,
                "recipient_phone": result.recipient_phone,
                "channel": result.channel,
                "priority": result.priority,
                "status": result.status,
                "message": result.message,
            }
            for result in dispatch_results
        ]

    return response
