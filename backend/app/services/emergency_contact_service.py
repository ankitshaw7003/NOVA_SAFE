
from app.schemas.emergency_contact import (
    EmergencyContact,
    EmergencyContactAlert,
)
from app.services.emergency_response_service import (
    EmergencyResponse,
)


def validate_emergency_contacts(
    contacts: list[EmergencyContact],
) -> list[EmergencyContact]:
    """
    Validate emergency contacts.

    Rules:
    - Maximum 5 active emergency contacts.
    - Maximum 2 active primary contacts.
    - No duplicate active phone numbers.
    - Inactive contacts are excluded.
    """

    active_contacts = [
        contact
        for contact in contacts
        if contact.is_active
    ]

    if len(active_contacts) > 5:
        raise ValueError(
            "A maximum of 5 emergency contacts is allowed."
        )

    primary_contacts = [
        contact
        for contact in active_contacts
        if contact.priority == "primary"
    ]

    if len(primary_contacts) > 2:
        raise ValueError(
            "A maximum of 2 primary emergency contacts is allowed."
        )

    normalized_numbers = [
        "".join(contact.phone_number.split())
        for contact in active_contacts
    ]

    if len(normalized_numbers) != len(set(normalized_numbers)):
        raise ValueError(
            "Duplicate emergency contact phone numbers are not allowed."
        )

    return active_contacts


def build_contact_alerts(
    contacts: list[EmergencyContact],
    emergency_response: EmergencyResponse,
) -> list[EmergencyContactAlert]:

    active_contacts = validate_emergency_contacts(contacts)

    if not emergency_response.emergency_action_required:
        return []

    alerts = []

    for contact in active_contacts:
        alerts.append(
            EmergencyContactAlert(
                contact_name=contact.name,
                phone_number=contact.phone_number,
                relationship=contact.relationship,
                priority=contact.priority,
                message=emergency_response.alert_message,
            )
        )

    return alerts

