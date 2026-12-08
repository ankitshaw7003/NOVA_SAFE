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
    priority="primary",
):
    return client.post(
        "/api/emergency-contacts",
        headers=headers,
        json={
            "name": name,
            "phone_number": phone_number,
            "relationship": "Family",
            "priority": priority,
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


def configure_emergency_pipeline(monkeypatch):
    now = datetime.now(timezone.utc)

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
        confirmed=True,
        risk_score=90.0,
        risk_level="Critical",
        emergency_action_required=True,
        message="Critical accident detected.",
    )

    emergency_event = SimpleNamespace(
        event_type="accident",
        confidence=0.95,
        severity=0.90,
        risk_score=90.0,
        risk_level="Critical",
        confirmed=True,
        emergency_action_required=True,
        created_at=now,
    )

    emergency_response = SimpleNamespace(
        event_type="accident",
        risk_level="Critical",
        confidence=0.95,
        severity=0.90,
        risk_score=90.0,
        confirmed=True,
        latitude=22.5726,
        longitude=88.3639,
        emergency_action_required=True,
        alert_message="Critical emergency detected.",
        created_at=now,
    )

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

    assert create_contact(
        client,
        user_one,
        "User One Emergency Contact",
        "+919876543210",
    ).status_code == 201

    assert create_contact(
        client,
        user_one,
        "Inactive Contact",
        "+919876543211",
        is_active=False,
    ).status_code == 201

    assert create_contact(
        client,
        user_two,
        "Other User Contact",
        "+919876543212",
    ).status_code == 201

    configure_emergency_pipeline(monkeypatch)

    captured_contacts = {}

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

    data = response.json()

    assert data["notification_outbox"]["queued_jobs"] == 0
    assert data["dispatch"] == []


def test_ai_assess_queues_all_active_contacts(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "Multi Contact User",
        "multi-contact-sos@example.com",
    )

    contacts = [
        ("Primary One", "+919876543210", True, "primary"),
        ("Primary Two", "+919876543211", True, "primary"),
        ("Secondary One", "+919876543212", True, "secondary"),
        ("Inactive Contact", "+919876543213", False, "primary"),
    ]

    for name, phone, active, priority in contacts:
        response = create_contact(
            client,
            headers,
            name,
            phone,
            is_active=active,
            priority=priority,
        )
        assert response.status_code == 201, response.text

    configure_emergency_pipeline(monkeypatch)

    # The SOS route must not invoke direct provider dispatch.
    def unexpected_direct_dispatch(*args, **kwargs):
        raise AssertionError(
            "SOS route unexpectedly called direct dispatch."
        )

    monkeypatch.setattr(
        sos,
        "dispatch_emergency_alerts",
        unexpected_direct_dispatch,
    )

    response = client.post(
        "/api/sos/ai-assess",
        json=sensor_payload(),
        headers=headers,
    )

    assert response.status_code == 200, response.text

    data = response.json()

    assert data["success"] is True
    assert len(data["alerts"]) == 3
    assert data["dispatch"] == []

    assert data["notification_outbox"]["status"] == "QUEUED"
    assert data["notification_outbox"]["queued_jobs"] == 7
    assert set(data["notification_outbox"]["channels"]) == {
        "sms",
        "voice_call",
        "push_notification",
    }

    expected_contacts = {
        "Primary One",
        "Primary Two",
        "Secondary One",
    }

    assert {
        alert["recipient_name"]
        for alert in data["alerts"]
    } == expected_contacts

    event_id = data["emergency_event"]["id"]

    with TestingSessionLocal() as db:
        from app.models.emergency_alert_dispatch import (
            EmergencyAlertDispatch,
        )
        from app.models.notification_outbox import (
            NotificationOutbox,
        )

        jobs = (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(jobs) == 7

        assert all(
            job.status == "PENDING"
            for job in jobs
        )

        assert all(
            job.attempt_count == 0
            for job in jobs
        )

        expected_channels = {
            "sms",
            "voice_call",
        }

        for contact_name in expected_contacts:
            contact_jobs = [
                job
                for job in jobs
                if job.recipient_name == contact_name
            ]

            assert len(contact_jobs) == 2

            assert {
                job.channel
                for job in contact_jobs
            } == expected_channels

        owner_push_jobs = [
            job
            for job in jobs
            if job.channel == "push_notification"
        ]

        assert len(owner_push_jobs) == 1

        owner_push = owner_push_jobs[0]

        assert owner_push.recipient_type == "sos_user"
        assert owner_push.recipient_name == "SOS user"
        assert owner_push.recipient_phone is None
        assert owner_push.relationship == "self"

        assert {
            job.recipient_name
            for job in jobs
            if job.recipient_type == "emergency_contact"
        } == expected_contacts

        dispatch_records = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .all()
        )

        assert dispatch_records == []


def test_ai_assess_without_active_contacts_creates_no_jobs(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "No Active Contact User",
        "no-active-contact@example.com",
    )

    response = create_contact(
        client,
        headers,
        "Inactive Contact",
        "+919876543210",
        is_active=False,
    )

    assert response.status_code == 201

    configure_emergency_pipeline(monkeypatch)

    response = client.post(
        "/api/sos/ai-assess",
        json=sensor_payload(),
        headers=headers,
    )

    assert response.status_code == 200, response.text

    data = response.json()

    assert data["success"] is True
    assert data["alerts"] == []
    assert data["dispatch"] == []

    assert data["notification_outbox"]["queued_jobs"] == 0
    assert data["notification_outbox"]["status"] == "NO_JOBS"

    event_id = data["emergency_event"]["id"]

    with TestingSessionLocal() as db:
        from app.models.emergency_alert_dispatch import (
            EmergencyAlertDispatch,
        )
        from app.models.notification_outbox import (
            NotificationOutbox,
        )

        jobs = (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id
                == event_id
            )
            .all()
        )

        dispatch_records = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .all()
        )

        assert jobs == []
        assert dispatch_records == []
