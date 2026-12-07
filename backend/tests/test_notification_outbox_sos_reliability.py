from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.api.routes import sos
from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.notification_outbox import NotificationOutbox
from app.services.notification_outbox_service import (
    enqueue_emergency_alerts as real_enqueue_emergency_alerts,
)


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

    return {
        "Authorization": (
            f"Bearer {login.json()['access_token']}"
        )
    }


def create_contact(
    client,
    headers,
    name="Emergency Contact",
    phone_number="+919876543210",
):
    response = client.post(
        "/api/emergency-contacts",
        headers=headers,
        json={
            "name": name,
            "phone_number": phone_number,
            "relationship": "Family",
            "priority": "primary",
            "is_active": True,
        },
    )

    assert response.status_code == 201, response.text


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


def configure_confirmed_temporal_pipeline(monkeypatch):
    now = datetime.now(timezone.utc)

    ai_result = SimpleNamespace(
        event_type="accident",
        confidence=0.95,
        severity=0.90,
        fall_detected=False,
        accident_detected=True,
        abnormal_activity_detected=False,
    )

    temporal_result = SimpleNamespace(
        event_type="accident",
        confidence=0.95,
        confirmed=True,
        samples_analyzed=2,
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
        "run_temporal_inference",
        lambda sensors: temporal_result,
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


def test_confirmed_temporal_sos_creates_event_and_outbox_jobs(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "Temporal Reliability User",
        "temporal-reliability@example.com",
    )

    create_contact(
        client,
        headers,
    )

    configure_confirmed_temporal_pipeline(monkeypatch)

    response = client.post(
        "/api/sos/ai-temporal-assess",
        headers=headers,
        json=[
            sensor_payload(),
            sensor_payload(),
        ],
    )

    assert response.status_code == 200, response.text

    data = response.json()

    assert data["success"] is True
    assert data["confirmed"] is True
    assert data["event_type"] == "accident"
    assert data["samples_analyzed"] == 2

    assert data["notification_outbox"]["status"] == "QUEUED"
    assert data["notification_outbox"]["queued_jobs"] == 3

    expected_channels = {
        "sms",
        "voice_call",
        "push_notification",
    }

    assert set(
        data["notification_outbox"]["channels"]
    ) == expected_channels

    assert data["dispatch"] == []
    assert len(data["alerts"]) == 1

    event_id = data["emergency_event"]["id"]

    with TestingSessionLocal() as db:
        event = db.get(
            EmergencyEventRecord,
            event_id,
        )

        assert event is not None
        assert event.emergency_type == "accident"
        assert event.risk_level == "Critical"

        jobs = (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(jobs) == 3

        assert {
            job.channel for job in jobs
        } == expected_channels

        assert all(
            job.status == "PENDING"
            for job in jobs
        )

        assert all(
            job.attempt_count == 0
            for job in jobs
        )


def test_temporal_sos_enqueue_failure_rolls_back_event_and_jobs(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    email = "temporal-rollback@example.com"

    headers = create_user(
        client,
        "Temporal Rollback User",
        email,
    )

    create_contact(
        client,
        headers,
    )

    configure_confirmed_temporal_pipeline(monkeypatch)

    def enqueue_then_fail(
        alerts,
        db,
        emergency_event_id,
        commit=True,
    ):
        # Stage all notification jobs in the current transaction.
        jobs = real_enqueue_emergency_alerts(
            alerts=alerts,
            db=db,
            emergency_event_id=emergency_event_id,
            commit=False,
        )

        assert len(jobs) == 3

        # Simulate a failure after the event and jobs have been
        # staged, but before the route's transaction commit.
        raise RuntimeError(
            "Simulated outbox enqueue failure."
        )

    monkeypatch.setattr(
        sos,
        "enqueue_emergency_alerts",
        enqueue_then_fail,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated outbox enqueue failure",
    ):
        client.post(
            "/api/sos/ai-temporal-assess",
            headers=headers,
            json=[
                sensor_payload(),
                sensor_payload(),
            ],
        )

    with TestingSessionLocal() as db:
        user = (
            db.query(User)
            .filter(User.email == email)
            .first()
        )

        assert user is not None

        event_count = (
            db.query(EmergencyEventRecord)
            .filter(
                EmergencyEventRecord.user_id == user.id
            )
            .count()
        )

        assert event_count == 0

        outbox_count = (
            db.query(NotificationOutbox)
            .count()
        )

        assert outbox_count == 0


def test_unconfirmed_temporal_sos_creates_no_event_or_jobs(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    email = "temporal-unconfirmed@example.com"

    headers = create_user(
        client,
        "Unconfirmed Temporal User",
        email,
    )

    temporal_result = SimpleNamespace(
        event_type="accident",
        confidence=0.40,
        confirmed=False,
        samples_analyzed=2,
    )

    monkeypatch.setattr(
        sos,
        "run_temporal_inference",
        lambda sensors: temporal_result,
    )

    def unexpected_ai_inference(sensor):
        raise AssertionError(
            "AI inference should not run for an unconfirmed "
            "temporal pattern."
        )

    monkeypatch.setattr(
        sos,
        "run_ai_inference",
        unexpected_ai_inference,
    )

    response = client.post(
        "/api/sos/ai-temporal-assess",
        headers=headers,
        json=[
            sensor_payload(),
            sensor_payload(),
        ],
    )

    assert response.status_code == 200, response.text

    data = response.json()

    assert data["success"] is True
    assert data["confirmed"] is False
    assert data["emergency_action_required"] is False
    assert data["alerts"] == []
    assert data["dispatch"] == []

    assert data["notification_outbox"]["status"] == "NOT_QUEUED"
    assert data["notification_outbox"]["queued_jobs"] == 0

    with TestingSessionLocal() as db:
        user = (
            db.query(User)
            .filter(User.email == email)
            .first()
        )

        assert user is not None

        event_count = (
            db.query(EmergencyEventRecord)
            .filter(
                EmergencyEventRecord.user_id == user.id
            )
            .count()
        )

        assert event_count == 0

        assert (
            db.query(NotificationOutbox).count()
            == 0
        )


def test_duplicate_enqueue_is_idempotent_within_same_uncommitted_transaction(
    test_client,
):
    from app.services.emergency_alert_service import EmergencyAlert

    client, TestingSessionLocal = test_client

    email = "same-transaction-idempotency@example.com"

    create_user(
        client,
        "Same Transaction Idempotency User",
        email,
    )

    with TestingSessionLocal() as db:
        user = (
            db.query(User)
            .filter(User.email == email)
            .first()
        )

        assert user is not None

        event = EmergencyEventRecord(
            user_id=user.id,
            emergency_type="accident",
            confidence=0.95,
            severity=0.90,
            risk_level="Critical",
            risk_score=90.0,
            confirmed=True,
            emergency_action_required=True,
            latitude=22.5726,
            longitude=88.3639,
            status="ACTIVE",
        )

        db.add(event)
        db.flush()

        event_id = event.id

        alert = EmergencyAlert(
            recipient_type="emergency_contact",
            priority="urgent",
            event_type="accident",
            risk_level="Critical",
            confidence=0.95,
            severity=0.90,
            risk_score=90.0,
            latitude=22.5726,
            longitude=88.3639,
            recipient_name="Idempotency Test Contact",
            recipient_phone="+919876543210",
            relationship="Family",
            message="NOVA SAFE same-transaction idempotency test.",
        )

        first_result = real_enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
            commit=False,
        )

        assert len(first_result) == 3

        first_ids = {
            job.id for job in first_result
        }

        first_keys = {
            job.idempotency_key for job in first_result
        }

        assert len(first_ids) == 3
        assert len(first_keys) == 3

        second_result = real_enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
            commit=False,
        )

        assert len(second_result) == 3

        second_ids = {
            job.id for job in second_result
        }

        second_keys = {
            job.idempotency_key for job in second_result
        }

        assert second_ids == first_ids
        assert second_keys == first_keys

        job_count = (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id
                == event_id
            )
            .count()
        )

        assert job_count == 3

        assert {
            job.channel for job in second_result
        } == {
            "sms",
            "voice_call",
            "push_notification",
        }

        # Neither enqueue call committed the transaction.
        db.rollback()

    # Confirm the rollback removed the event and all staged jobs.
    with TestingSessionLocal() as verification_db:
        assert (
            verification_db.get(
                EmergencyEventRecord,
                event_id,
            )
            is None
        )

        assert (
            verification_db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id
                == event_id
            )
            .count()
            == 0
        )
