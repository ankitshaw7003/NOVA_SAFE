from types import SimpleNamespace

from app.api.routes import sos
from app.models.emergency_event import EmergencyEventRecord


TEST_PASSWORD = "SecureTestPassword123"


def create_user(client, name, email):
    registration = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": TEST_PASSWORD,
        },
    )

    assert registration.status_code == 201

    login = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": TEST_PASSWORD,
        },
    )

    assert login.status_code == 200

    token = login.json()["access_token"]

    return {
        "Authorization": f"Bearer {token}"
    }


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


def configure_emergency_ai(monkeypatch):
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
        risk_score=0.90,
        risk_level="Critical",
        confirmed=True,
        emergency_action_required=True,
        message="Emergency detected.",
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
        "build_emergency_alerts",
        lambda **kwargs: [],
    )

    monkeypatch.setattr(
        sos,
        "dispatch_emergency_alerts",
        lambda alerts, db, emergency_event_id: [],
    )


def trigger_ai_sos(client, headers):
    return client.post(
        "/api/sos/ai-assess",
        headers=headers,
        json=sensor_payload(),
    )


def create_emergency_event(
    client,
    headers,
    monkeypatch,
):
    configure_emergency_ai(monkeypatch)

    response = trigger_ai_sos(client, headers)

    assert response.status_code == 200

    return response.json()["emergency_event"]["id"]


def update_event_status(
    client,
    headers,
    event_id,
    new_status,
):
    return client.patch(
        f"/api/emergency-events/{event_id}/status",
        headers=headers,
        json={"status": new_status},
    )


def test_emergency_event_is_persisted(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "Persistence User",
        "persistence@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    with TestingSessionLocal() as db:
        record = db.get(
            EmergencyEventRecord,
            event_id,
        )

        assert record is not None
        assert record.emergency_type == "accident"
        assert record.confidence == 0.95
        assert record.severity == 0.90
        assert record.risk_score == 0.90
        assert record.risk_level == "Critical"
        assert record.latitude == 22.5726
        assert record.longitude == 88.3639
        assert record.status == "ACTIVE"


def test_emergency_history_requires_authentication(
    test_client,
):
    client, _ = test_client

    response = client.get(
        "/api/emergency-events"
    )

    assert response.status_code == 401


def test_user_can_only_access_own_emergency_events(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    user_one_headers = create_user(
        client,
        "First User",
        "first-event@example.com",
    )

    user_two_headers = create_user(
        client,
        "Second User",
        "second-event@example.com",
    )

    first_event_id = create_emergency_event(
        client,
        user_one_headers,
        monkeypatch,
    )

    second_event_id = create_emergency_event(
        client,
        user_two_headers,
        monkeypatch,
    )

    history = client.get(
        "/api/emergency-events",
        headers=user_one_headers,
    )

    assert history.status_code == 200

    data = history.json()

    assert data["total"] == 1
    assert len(data["events"]) == 1
    assert data["events"][0]["id"] == first_event_id

    other_user_event = client.get(
        f"/api/emergency-events/{second_event_id}",
        headers=user_one_headers,
    )

    assert other_user_event.status_code == 404


def test_user_can_retrieve_own_emergency_event(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    headers = create_user(
        client,
        "History User",
        "history@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    detail = client.get(
        f"/api/emergency-events/{event_id}",
        headers=headers,
    )

    assert detail.status_code == 200
    assert detail.json()["event"]["id"] == event_id
    assert detail.json()["event"]["emergency_type"] == "accident"


def test_active_event_can_be_acknowledged(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "Acknowledge User",
        "acknowledge@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    response = update_event_status(
        client,
        headers,
        event_id,
        "ACKNOWLEDGED",
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["event"]["status"] == "ACKNOWLEDGED"

    with TestingSessionLocal() as db:
        record = db.get(EmergencyEventRecord, event_id)
        assert record.status == "ACKNOWLEDGED"


def test_acknowledged_event_can_be_resolved(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    headers = create_user(
        client,
        "Resolve User",
        "resolve@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    acknowledge = update_event_status(
        client,
        headers,
        event_id,
        "ACKNOWLEDGED",
    )

    assert acknowledge.status_code == 200

    resolve = update_event_status(
        client,
        headers,
        event_id,
        "RESOLVED",
    )

    assert resolve.status_code == 200
    assert resolve.json()["event"]["status"] == "RESOLVED"


def test_active_event_can_be_cancelled(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    headers = create_user(
        client,
        "Cancel User",
        "cancel@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    response = update_event_status(
        client,
        headers,
        event_id,
        "CANCELLED",
    )

    assert response.status_code == 200
    assert response.json()["event"]["status"] == "CANCELLED"


def test_resolved_event_cannot_be_reopened(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    headers = create_user(
        client,
        "Terminal User",
        "terminal@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    acknowledge = update_event_status(
        client,
        headers,
        event_id,
        "ACKNOWLEDGED",
    )

    assert acknowledge.status_code == 200

    resolve = update_event_status(
        client,
        headers,
        event_id,
        "RESOLVED",
    )

    assert resolve.status_code == 200

    reopen = update_event_status(
        client,
        headers,
        event_id,
        "ACKNOWLEDGED",
    )

    assert reopen.status_code == 409


def test_invalid_status_transition_returns_conflict(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    headers = create_user(
        client,
        "Invalid Transition User",
        "invalid-transition@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    response = update_event_status(
        client,
        headers,
        event_id,
        "ACTIVE",
    )

    assert response.status_code == 422


def test_user_cannot_update_another_users_event(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    owner_headers = create_user(
        client,
        "Event Owner",
        "event-owner@example.com",
    )

    other_headers = create_user(
        client,
        "Other User",
        "other-user@example.com",
    )

    event_id = create_emergency_event(
        client,
        owner_headers,
        monkeypatch,
    )

    response = update_event_status(
        client,
        other_headers,
        event_id,
        "RESOLVED",
    )

    assert response.status_code == 404

    with TestingSessionLocal() as db:
        record = db.get(EmergencyEventRecord, event_id)
        assert record.status == "ACTIVE"


def test_status_update_requires_authentication(
    test_client,
    monkeypatch,
):
    client, _ = test_client

    headers = create_user(
        client,
        "Authentication User",
        "status-auth@example.com",
    )

    event_id = create_emergency_event(
        client,
        headers,
        monkeypatch,
    )

    response = client.patch(
        f"/api/emergency-events/{event_id}/status",
        json={"status": "RESOLVED"},
    )

    assert response.status_code == 401
