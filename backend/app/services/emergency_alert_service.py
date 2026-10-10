from dataclasses import dataclass

from backend.app.schemas.emergency_contact import (
    EmergencyContact,
)
from backend.app.services.emergency_contact_service import (
    build_contact_alerts,
)
from backend.app.services.emergency_response_service import (
    EmergencyResponse,
)


@dataclass
class EmergencyAlert:
    recipient_type: str
    priority: str
    event_type: str
    risk_level: str
    confidence: float
    severity: float
    risk_score: float
    latitude: float | None
    longitude: float | None
    recipient_name: str
    recipient_phone: str
    relationship: str
    message: str


def determine_alert_priority(
    risk_level: str,
) -> str:
    if risk_level == "Critical":
        return "urgent"

    if risk_level == "High":
        return "high"

    if risk_level == "Medium":
        return "normal"

    return "low"


def build_emergency_alerts(
    emergency_response: EmergencyResponse,
    contacts: list[EmergencyContact] | None = None,
) -> list[EmergencyAlert]:
    if not emergency_response.emergency_action_required:
        return []

    if contacts is None:
        return [
            EmergencyAlert(
                recipient_type="emergency_contact",
                priority=determine_alert_priority(
                    emergency_response.risk_level
                ),
                event_type=emergency_response.event_type,
                risk_level=emergency_response.risk_level,
                confidence=emergency_response.confidence,
                severity=emergency_response.severity,
                risk_score=emergency_response.risk_score,
                latitude=emergency_response.latitude,
                longitude=emergency_response.longitude,
                recipient_name="Emergency Contact",
                recipient_phone="",
                relationship="unknown",
                message=emergency_response.alert_message,
            )
        ]

    contact_alerts = build_contact_alerts(
        contacts=contacts,
        emergency_response=emergency_response,
    )

    return [
        EmergencyAlert(
            recipient_type="emergency_contact",
            priority=determine_alert_priority(
                emergency_response.risk_level
            ),
            event_type=emergency_response.event_type,
            risk_level=emergency_response.risk_level,
            confidence=emergency_response.confidence,
            severity=emergency_response.severity,
            risk_score=emergency_response.risk_score,
            latitude=emergency_response.latitude,
            longitude=emergency_response.longitude,
            recipient_name=alert.contact_name,
            recipient_phone=alert.phone_number,
            relationship=alert.relationship,
            message=alert.message,
        )
        for alert in contact_alerts
    ]
