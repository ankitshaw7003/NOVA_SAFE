
from datetime import datetime, timezone
from types import SimpleNamespace

from app.api.routes import sos


TEST_PASSWORD = "SecureTestPassword123"


def create_user(client, name, email):
    response = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": TEST_PASSWORD,
        },
    )
    assert response.status_code == 201

    login = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": TEST_PASSWORD,
        },
    )
    assert login.status_code == 200

    return {
        "Authorization": (
            f"Bearer {login.json()['access_token']}"
        )
    }


def create_contact(
    client,
    headers,
    name,
    phone_number,
    is_active=True,
):
    return client.post(
        "/api/emergency-contacts",
        headers=headers,
        json={
            "name": name,
            "phone_number": phone_number,
            "relationship": "Family",
            "priority": "primary",
            "is_active": is_active,
        },
    )


def sensor_payload():
    return {
        "timestamp": 1765000000.0,
        "acceleration_x": 1.0,
        "acceleration_y": 1.0,
        "acceleration_z": 1.0,
        "gyroscope_x": 0.1,
        "gyroscope_y": 0.1,
        "gyroscope_z": 0.1,
        "gps_speed": 10.0,
        "latitude": 22.5726,
        "longitude": 88.3639,
    }


def test_ai_assess_requires_authentication(test_client):
    client, _ = test_client

    response = client.post(
        "/api/sos/ai-assess",
        json=sensor_payload(),
    )

    assert response.status_code == 401


def test_ai_temporal_assess_requires_authentication(test_client):
    client, _ = test_client

    response = client.post(
        "/api/sos/ai-temporal-assess",
        json=[sensor_payload()],
    )

    assert response.status_code == 401


def test_ai_assess_uses_only_users_active_contacts(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    user_one = create_user(
        client,
        "User One",
        "sos-user-one@example.com",
    )

    user_two = create_user(
        client,
        "User Two",
        "sos-user-two@example.com",
    )

    active_contact = create_contact(
        client,
        user_one,
        "User One Emergency Contact",
        "+919876543210",
    )
    assert active_contact.status_code == 201

    inactive_contact = create_contact(
        client,
        user_one,
        "Inactive Contact",
        "+919876543211",
        is_active=False,
    )
    assert inactive_contact.status_code == 201

    other_user_contact = create_contact(
        client,
        user_two,
        "Other User Contact",
        "+919876543212",
    )
    assert other_user_contact.status_code == 201

    ai_result = SimpleNamespace(
        event_type="accident",
        confidence=0.95,
        severity=0.90,
        fall_detected=False,
        accident_detected=True,
        abnormal_activity_detected=False,
    )

    decision = SimpleNamespace(
        event_type="accident",
        confidence=0.95,
        severity=0.90,
        confirmed=False,
        risk_score=90.0,
        risk_level="Critical",
        emergency_action_required=True,
        message="Emergency detected.",
    )

    now = datetime.now(timezone.utc)

    emergency_event = SimpleNamespace(
        event_type="accident",
        confidence=0.95,
        severity=0.90,
        risk_score=90.0,
        risk_level="Critical",
        confirmed=False,
        emergency_action_required=True,
        created_at=now,
    )

    emergency_response = SimpleNamespace(
        event_type="accident",
        risk_level="Critical",
        confidence=0.95,
        severity=0.90,
        risk_score=90.0,
        confirmed=False,
        latitude=22.5726,
        longitude=88.3639,
        emergency_action_required=True,
        alert_message="Test emergency alert.",
        created_at=now,
    )

    captured_contacts = {}

    monkeypatch.setattr(
        sos,
        "run_ai_inference",
        lambda sensor: ai_result,
    )

    monkeypatch.setattr(
        sos,
        "make_emergency_decision",
        lambda **kwargs: decision,
    )

    monkeypatch.setattr(
        sos,
        "process_emergency_decision",
        lambda decision: emergency_event,
    )

    monkeypatch.setattr(
        sos,
        "prepare_emergency_response",
        lambda **kwargs: emergency_response,
    )

    def capture_alert_contacts(
        emergency_response,
        contacts,
    ):
        captured_contacts["contacts"] = contacts
        return []

    monkeypatch.setattr(
        sos,
        "build_emergency_alerts",
        capture_alert_contacts,
    )

    monkeypatch.setattr(
        sos,
        "dispatch_emergency_alerts",
        lambda alerts, db, emergency_event_id: [],
    )

    response = client.post(
        "/api/sos/ai-assess",
        json=sensor_payload(),
        headers=user_one,
    )

    assert response.status_code == 200

    contacts = captured_contacts["contacts"]

    assert len(contacts) == 1
    assert contacts[0].name == "User One Emergency Contact"
    assert contacts[0].phone_number == "+919876543210"
    assert contacts[0].is_active is True

    assert all(
        contact.name != "Inactive Contact"
        for contact in contacts
    )

    assert all(
        contact.name != "Other User Contact"
        for contact in contacts
    )

