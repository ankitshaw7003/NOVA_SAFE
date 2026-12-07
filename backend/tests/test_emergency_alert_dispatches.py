from datetime import datetime, timezone
from types import SimpleNamespace

from app.api.routes import sos
from app.models import User
from app.models.emergency_alert_dispatch import EmergencyAlertDispatch
from app.models.emergency_event import EmergencyEventRecord
from app.services import alert_dispatch_service
from app.services.alert_dispatch_persistence_service import (
    persist_alert_dispatch,
)
from app.services.emergency_alert_service import EmergencyAlert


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
        "Authorization": f"Bearer {login.json()['access_token']}"
    }


def create_event(TestingSessionLocal, email):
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
        db.commit()
        db.refresh(event)

        return event.id


def create_alert():
    return EmergencyAlert(
        recipient_type="emergency_contact",
        priority="urgent",
        event_type="accident",
        risk_level="Critical",
        confidence=0.95,
        severity=0.90,
        risk_score=90.0,
        latitude=22.5726,
        longitude=88.3639,
        recipient_name="Emergency Contact",
        recipient_phone="+919876543210",
        relationship="Family",
        message="NOVA SAFE emergency test alert.",
    )


def test_all_three_channels_are_persisted(
    test_client,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "Dispatch User",
        "dispatch-user@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "dispatch-user@example.com",
    )

    alert = create_alert()

    with TestingSessionLocal() as db:
        results = alert_dispatch_service.dispatch_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        records = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(results) == 3
        assert len(records) == 3

        assert {
            result.channel for result in results
        } == {
            "sms",
            "voice_call",
            "push_notification",
        }

        assert all(
            result.status == "PREPARED"
            for result in results
        )

        assert all(
            result.dispatch_id is not None
            for result in results
        )

        assert all(
            result.attempt_number == 1
            for result in results
        )

        assert all(
            record.emergency_event_id == event_id
            for record in records
        )

        assert all(
            record.provider_message
            for record in records
        )


def test_sms_provider_failure_does_not_stop_other_channels(
    test_client,
    monkeypatch,
):
    client, TestingSessionLocal = test_client

    create_user(
        client,
        "Provider Failure User",
        "provider-failure@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "provider-failure@example.com",
    )

    alert = create_alert()

    def failing_sms_provider(**kwargs):
        raise RuntimeError("Test SMS provider failure")

    monkeypatch.setattr(
        alert_dispatch_service.sms_provider,
        "send",
        failing_sms_provider,
    )

    with TestingSessionLocal() as db:
        results = alert_dispatch_service.dispatch_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        assert len(results) == 3

        statuses = {
            result.channel: result.status
            for result in results
        }

        assert statuses["sms"] == "FAILED"
        assert statuses["voice_call"] == "PREPARED"
        assert statuses["push_notification"] == "PREPARED"

        records = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(records) == 3


def test_dispatch_attempt_number_increments(
    test_client,
):
    client, TestingSessionLocal = test_client

    create_user(
        client,
        "Retry User",
        "retry-user@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "retry-user@example.com",
    )

    alert = create_alert()

    with TestingSessionLocal() as db:
        first = alert_dispatch_service.dispatch_sms(
            alert=alert,
            db=db,
            emergency_event_id=event_id,
        )

        second = alert_dispatch_service.dispatch_sms(
            alert=alert,
            db=db,
            emergency_event_id=event_id,
        )

        assert first.attempt_number == 1
        assert second.attempt_number == 2

        assert first.dispatch_id != second.dispatch_id

        records = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id,
                EmergencyAlertDispatch.channel == "sms",
            )
            .all()
        )

        assert len(records) == 2


def test_dispatch_history_requires_authentication(
    test_client,
):
    client, _ = test_client

    response = client.get(
        "/api/emergency-events/1/dispatches"
    )

    assert response.status_code == 401


def test_user_can_retrieve_own_dispatch_history(
    test_client,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "History Owner",
        "dispatch-history-owner@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "dispatch-history-owner@example.com",
    )

    with TestingSessionLocal() as db:
        for channel, provider in [
            ("sms", "mock_sms_provider"),
            ("voice_call", "mock_voice_provider"),
            ("push_notification", "mock_push_provider"),
        ]:
            persist_alert_dispatch(
                db=db,
                emergency_event_id=event_id,
                recipient_type="emergency_contact",
                recipient_name="History Contact",
                recipient_phone="+919876543210",
                relationship="Family",
                channel=channel,
                priority="urgent",
                provider=provider,
                status="prepared",
                provider_message="Test dispatch message.",
            )

    response = client.get(
        f"/api/emergency-events/{event_id}/dispatches",
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["emergency_event_id"] == event_id
    assert data["total"] == 3
    assert len(data["dispatches"]) == 3

    assert {
        item["channel"]
        for item in data["dispatches"]
    } == {
        "sms",
        "voice_call",
        "push_notification",
    }


def test_user_cannot_access_another_users_dispatch_history(
    test_client,
):
    client, TestingSessionLocal = test_client

    owner_headers = create_user(
        client,
        "Dispatch Owner",
        "dispatch-owner@example.com",
    )

    other_headers = create_user(
        client,
        "Other Dispatch User",
        "other-dispatch-user@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "dispatch-owner@example.com",
    )

    with TestingSessionLocal() as db:
        persist_alert_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_type="emergency_contact",
            recipient_name="Private Contact",
            recipient_phone="+919876543210",
            relationship="Family",
            channel="sms",
            priority="urgent",
            provider="mock_sms_provider",
            status="prepared",
            provider_message="Private test message.",
        )

    owner_response = client.get(
        f"/api/emergency-events/{event_id}/dispatches",
        headers=owner_headers,
    )

    assert owner_response.status_code == 200

    other_response = client.get(
        f"/api/emergency-events/{event_id}/dispatches",
        headers=other_headers,
    )

    assert other_response.status_code == 404


def test_owned_event_can_have_empty_dispatch_history(
    test_client,
):
    client, TestingSessionLocal = test_client

    headers = create_user(
        client,
        "Empty History User",
        "empty-dispatch-history@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "empty-dispatch-history@example.com",
    )

    response = client.get(
        f"/api/emergency-events/{event_id}/dispatches",
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["total"] == 0
    assert data["dispatches"] == []


def test_invalid_dispatch_status_is_rejected(
    test_client,
):
    client, TestingSessionLocal = test_client

    create_user(
        client,
        "Invalid Status User",
        "invalid-dispatch-status@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "invalid-dispatch-status@example.com",
    )

    with TestingSessionLocal() as db:
        try:
            persist_alert_dispatch(
                db=db,
                emergency_event_id=event_id,
                recipient_type="emergency_contact",
                recipient_name="Test Contact",
                recipient_phone="+919876543210",
                relationship="Family",
                channel="sms",
                priority="urgent",
                provider="mock_sms_provider",
                status="UNKNOWN",
                provider_message="Invalid status test.",
            )
        except ValueError as exc:
            assert "Unsupported dispatch status" in str(exc)
        else:
            raise AssertionError(
                "Invalid dispatch status was accepted."
            )


def test_authenticated_sos_persists_event_and_all_dispatch_channels(
    test_client,
    monkeypatch,
):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    client, TestingSessionLocal = test_client

    email = "sos-dispatch-e2e@example.com"

    headers = create_user(
        client,
        "SOS Dispatch E2E User",
        email,
    )

    contact_response = client.post(
        "/api/emergency-contacts",
        headers=headers,
        json={
            "name": "E2E Emergency Contact",
            "phone_number": "+919876543210",
            "relationship": "Family",
            "priority": "primary",
            "is_active": True,
        },
    )

    assert contact_response.status_code == 201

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

    response = client.post(
        "/api/sos/ai-assess",
        json={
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
        },
        headers=headers,
    )

    assert response.status_code == 200

    response_data = response.json()

    assert response_data["success"] is True
    assert response_data["event_type"] == "accident"
    assert response_data["risk_level"] == "Critical"
    assert response_data["emergency_action_required"] is True

    event_id = response_data["emergency_event"]["id"]

    assert event_id is not None
    assert len(response_data["alerts"]) == 1

    assert (
        response_data["alerts"][0]["recipient_name"]
        == "E2E Emergency Contact"
    )

    assert (
        response_data["alerts"][0]["recipient_phone"]
        == "+919876543210"
    )

    # SOS assessment now queues jobs instead of dispatching
    # directly through providers.
    assert response_data["dispatch"] == []

    outbox_summary = response_data["notification_outbox"]

    assert outbox_summary["status"] == "QUEUED"
    assert outbox_summary["queued_jobs"] == 3

    expected_channels = {
        "sms",
        "voice_call",
        "push_notification",
    }

    assert set(outbox_summary["channels"]) == expected_channels

    from app.models.notification_outbox import NotificationOutbox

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

        records = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .all()
        )

        assert records == []

    history_response = client.get(
        f"/api/emergency-events/{event_id}/dispatches",
        headers=headers,
    )

    assert history_response.status_code == 200

    history = history_response.json()

    assert history["success"] is True
    assert history["emergency_event_id"] == event_id
    assert history["total"] == 0
    assert history["dispatches"] == []


def test_automated_dispatch_suppresses_duplicate_provider_calls(
    test_client,
    monkeypatch,
):
    from app.models.emergency_dispatch_claim import EmergencyDispatchClaim

    client, TestingSessionLocal = test_client

    create_user(
        client,
        "Duplicate Dispatch User",
        "duplicate-dispatch@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "duplicate-dispatch@example.com",
    )

    alert = create_alert()

    calls = {
        "sms": 0,
        "voice_call": 0,
        "push_notification": 0,
    }

    original_sms = alert_dispatch_service.sms_provider.send
    original_voice = alert_dispatch_service.voice_provider.call
    original_push = alert_dispatch_service.push_provider.send

    def tracked_sms(**kwargs):
        calls["sms"] += 1
        return original_sms(**kwargs)

    def tracked_voice(**kwargs):
        calls["voice_call"] += 1
        return original_voice(**kwargs)

    def tracked_push(**kwargs):
        calls["push_notification"] += 1
        return original_push(**kwargs)

    monkeypatch.setattr(
        alert_dispatch_service.sms_provider,
        "send",
        tracked_sms,
    )
    monkeypatch.setattr(
        alert_dispatch_service.voice_provider,
        "call",
        tracked_voice,
    )
    monkeypatch.setattr(
        alert_dispatch_service.push_provider,
        "send",
        tracked_push,
    )

    with TestingSessionLocal() as db:
        first_results = alert_dispatch_service.dispatch_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        second_results = alert_dispatch_service.dispatch_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        history = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .all()
        )

        claims = (
            db.query(EmergencyDispatchClaim)
            .filter(
                EmergencyDispatchClaim.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(first_results) == 3
        assert second_results == []

        assert calls == {
            "sms": 1,
            "voice_call": 1,
            "push_notification": 1,
        }

        assert len(history) == 3
        assert len(claims) == 3

        assert all(
            claim.status == "COMPLETED"
            for claim in claims
        )


def test_failed_sms_retries_without_repeating_successful_channels(
    test_client,
    monkeypatch,
):
    from app.models.emergency_dispatch_claim import EmergencyDispatchClaim

    client, TestingSessionLocal = test_client

    create_user(
        client,
        "Independent Retry User",
        "independent-retry@example.com",
    )

    event_id = create_event(
        TestingSessionLocal,
        "independent-retry@example.com",
    )

    alert = create_alert()

    calls = {
        "sms": 0,
        "voice_call": 0,
        "push_notification": 0,
    }

    original_sms = alert_dispatch_service.sms_provider.send
    original_voice = alert_dispatch_service.voice_provider.call
    original_push = alert_dispatch_service.push_provider.send

    def sometimes_failing_sms(**kwargs):
        calls["sms"] += 1

        if calls["sms"] == 1:
            raise RuntimeError("Temporary SMS failure")

        return original_sms(**kwargs)

    def tracked_voice(**kwargs):
        calls["voice_call"] += 1
        return original_voice(**kwargs)

    def tracked_push(**kwargs):
        calls["push_notification"] += 1
        return original_push(**kwargs)

    monkeypatch.setattr(
        alert_dispatch_service.sms_provider,
        "send",
        sometimes_failing_sms,
    )
    monkeypatch.setattr(
        alert_dispatch_service.voice_provider,
        "call",
        tracked_voice,
    )
    monkeypatch.setattr(
        alert_dispatch_service.push_provider,
        "send",
        tracked_push,
    )

    with TestingSessionLocal() as db:
        first_results = alert_dispatch_service.dispatch_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        assert len(first_results) == 3

        first_statuses = {
            result.channel: result.status
            for result in first_results
        }

        assert first_statuses == {
            "sms": "FAILED",
            "voice_call": "PREPARED",
            "push_notification": "PREPARED",
        }

        retry_results = alert_dispatch_service.dispatch_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        assert len(retry_results) == 1
        assert retry_results[0].channel == "sms"
        assert retry_results[0].status == "PREPARED"
        assert retry_results[0].attempt_number == 2

        assert calls == {
            "sms": 2,
            "voice_call": 1,
            "push_notification": 1,
        }

        history = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(history) == 4

        sms_history = [
            record
            for record in history
            if record.channel == "sms"
        ]

        assert len(sms_history) == 2
        assert sorted(
            record.attempt_number
            for record in sms_history
        ) == [1, 2]

        claims = (
            db.query(EmergencyDispatchClaim)
            .filter(
                EmergencyDispatchClaim.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(claims) == 3
        assert all(
            claim.status == "COMPLETED"
            for claim in claims
        )

        sms_claim = next(
            claim
            for claim in claims
            if claim.channel == "sms"
        )

        assert sms_claim.attempt_number == 2
