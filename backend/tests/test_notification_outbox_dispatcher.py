import pytest

from app.providers.push_provider import (
    PushProviderPermanentError,
    PushProviderRetryableError,
)

from types import SimpleNamespace

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.emergency_alert_dispatch import EmergencyAlertDispatch
from app.models.notification_outbox import NotificationOutbox

from app.services.emergency_alert_service import EmergencyAlert

from app.services.notification_outbox_service import (
    enqueue_emergency_alerts,
)

from app.services import notification_outbox_dispatcher as dispatcher


TEST_PASSWORD = "SecureTestPassword123"


def prepare_one_job(test_client, email, channel):
    client, TestingSessionLocal = test_client

    response = client.post(
        "/api/auth/register",
        json={
            "name": "Dispatcher Test User",
            "email": email,
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 201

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
            recipient_name="Test Contact",
            recipient_phone="+919876543210",
            relationship="Family",
            message="NOVA SAFE dispatcher test.",
        )

        enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        selected_job = (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id == event_id,
                NotificationOutbox.channel == channel,
            )
            .first()
        )

        assert selected_job is not None

        selected_id = selected_job.id

        db.query(NotificationOutbox).filter(
            NotificationOutbox.emergency_event_id == event_id,
            NotificationOutbox.id != selected_id,
        ).delete(synchronize_session=False)

        db.commit()

    return TestingSessionLocal, event_id, selected_id


@pytest.mark.parametrize(
    "channel",
    [
        "sms",
        "voice_call",
        "push_notification",
    ],
)
def test_dispatcher_processes_each_mock_channel(
    test_client,
    monkeypatch,
    channel,
):
    TestingSessionLocal, event_id, job_id = prepare_one_job(
        test_client,
        f"dispatcher-{channel}@example.com",
        channel,
    )

    fake_result = SimpleNamespace(
        status="prepared",
        provider=f"mock_{channel}_provider",
        message="Mock provider prepared successfully.",
        provider_message_id=None,
    )

    if channel == "sms":

        monkeypatch.setattr(
            dispatcher.sms_provider,
            "send",
            lambda **kwargs: fake_result,
        )

    elif channel == "voice_call":

        monkeypatch.setattr(
            dispatcher.voice_provider,
            "call",
            lambda **kwargs: fake_result,
        )

    else:

        monkeypatch.setattr(
            dispatcher.push_provider,
            "send",
            lambda **kwargs: fake_result,
        )

    with TestingSessionLocal() as db:

        result = dispatcher.process_next_job(db)

        assert result is not None
        assert result.job_id == job_id
        assert result.channel == channel
        assert result.status == "SENT"

        job = db.get(
            NotificationOutbox,
            job_id,
        )

        assert job is not None
        assert job.status == "SENT"
        assert job.provider == fake_result.provider
        assert job.attempt_count == 1

        history_count = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .count()
        )

        assert history_count == 0


def test_dispatcher_retries_when_provider_raises(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, _, job_id = prepare_one_job(
        test_client,
        "dispatcher-failure@example.com",
        "sms",
    )

    def failing_send(**kwargs):
        raise RuntimeError(
            "Simulated provider outage"
        )

    monkeypatch.setattr(
        dispatcher.sms_provider,
        "send",
        failing_send,
    )

    with TestingSessionLocal() as db:

        result = dispatcher.process_next_job(db)

        assert result is not None
        assert result.job_id == job_id
        assert result.status == "RETRY"

        assert result.error == "Provider processing error."

        job = db.get(
            NotificationOutbox,
            job_id,
        )

        assert job is not None
        assert job.status == "RETRY"
        assert job.attempt_count == 1
        assert job.next_attempt_at is not None
        assert job.last_error is not None


def test_dispatcher_returns_none_when_queue_is_empty(
    test_client,
):
    _, TestingSessionLocal = test_client

    with TestingSessionLocal() as db:

        result = dispatcher.process_next_job(db)

        assert result is None


def test_dispatcher_fails_invalid_sms_job(
    test_client,
):
    TestingSessionLocal, _, job_id = prepare_one_job(
        test_client,
        "dispatcher-invalid-phone@example.com",
        "sms",
    )

    with TestingSessionLocal() as db:

        job = db.get(
            NotificationOutbox,
            job_id,
        )

        assert job is not None

        job.recipient_phone = None
        db.commit()

        result = dispatcher.process_next_job(db)

        assert result is not None
        assert result.status == "FAILED"

        db.refresh(job)

        assert job.status == "FAILED"

        assert (
            "no recipient phone"
            in job.last_error.lower()
        )

def test_all_invalid_firebase_tokens_commit_cleanup_with_failed_job(
    test_client,
    monkeypatch,
):
    import hashlib

    from app.models.emergency_event import EmergencyEventRecord
    from app.models.notification_outbox import NotificationOutbox
    from app.models.user_device import UserDevice
    from app.providers import push_provider as push_module

    class FakeUnregisteredError(Exception):
        pass

    TestingSessionLocal, event_id, job_id = prepare_one_job(
        test_client,
        "dispatcher-all-invalid@example.com",
        "push_notification",
    )

    token = "dispatcher-invalid-firebase-token"

    with TestingSessionLocal() as db:
        event = db.get(EmergencyEventRecord, event_id)

        assert event is not None
        assert event.user_id is not None

        device = UserDevice(
            user_id=event.user_id,
            fcm_token=token,
            token_hash=hashlib.sha256(
                token.encode("utf-8")
            ).hexdigest(),
            platform="android",
            device_name="Invalid Token Test",
            is_active=True,
        )

        db.add(device)
        db.commit()
        device_id = device.id

    monkeypatch.setattr(
        push_module,
        "get_firebase_app",
        lambda: object(),
    )

    monkeypatch.setattr(
        push_module.messaging,
        "UnregisteredError",
        FakeUnregisteredError,
    )

    def fake_send_each(messages, app=None):
        return SimpleNamespace(
            responses=[
                SimpleNamespace(
                    success=False,
                    exception=FakeUnregisteredError(
                        "Registration token is invalid."
                    ),
                )
                for _ in messages
            ]
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        fake_send_each,
    )

    with TestingSessionLocal() as db:
        result = dispatcher.process_next_job(db)

        assert result is not None
        assert result.job_id == job_id
        assert result.channel == "push_notification"
        assert result.status == "FAILED"
        assert result.provider == "firebase_fcm"

        job = db.get(NotificationOutbox, job_id)
        device = db.get(UserDevice, device_id)

        assert job is not None
        assert device is not None

        db.refresh(job)
        db.refresh(device)

        assert job.status == "FAILED"
        assert job.lease_token is None
        assert job.lease_expires_at is None

        assert device.is_active is False

    # Verify persistence from a completely new database session.
    with TestingSessionLocal() as db:
        persisted_job = db.get(NotificationOutbox, job_id)
        persisted_device = db.get(UserDevice, device_id)

        assert persisted_job.status == "FAILED"
        assert persisted_device.is_active is False




def test_dispatcher_permanently_fails_firebase_configuration_error(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, _, job_id = prepare_one_job(
        test_client,
        "dispatcher-firebase-permanent@example.com",
        "push_notification",
    )

    def permanent_failure(**kwargs):
        raise PushProviderPermanentError(
            "Firebase is disabled or incorrectly configured."
        )

    monkeypatch.setattr(
        dispatcher.push_provider,
        "send",
        permanent_failure,
    )

    with TestingSessionLocal() as db:
        result = dispatcher.process_next_job(db)

        assert result is not None
        assert result.job_id == job_id
        assert result.status == "FAILED"
        assert result.provider == "firebase_fcm"

        job = db.get(NotificationOutbox, job_id)

        assert job is not None
        assert job.status == "FAILED"
        assert job.lease_token is None
        assert job.lease_expires_at is None
        assert "incorrectly configured" in job.last_error


def test_dispatcher_retries_temporary_firebase_failure(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, _, job_id = prepare_one_job(
        test_client,
        "dispatcher-firebase-retry@example.com",
        "push_notification",
    )

    def temporary_failure(**kwargs):
        raise PushProviderRetryableError(
            "Firebase temporarily unavailable."
        )

    monkeypatch.setattr(
        dispatcher.push_provider,
        "send",
        temporary_failure,
    )

    with TestingSessionLocal() as db:
        result = dispatcher.process_next_job(db)

        assert result is not None
        assert result.job_id == job_id
        assert result.status == "RETRY"
        assert result.provider == "firebase_fcm"
        assert result.error == "Firebase temporary delivery failure."

        job = db.get(NotificationOutbox, job_id)

        assert job is not None
        assert job.status == "RETRY"
        assert job.lease_token is None
        assert job.lease_expires_at is None
        assert job.next_attempt_at is not None


def test_dispatcher_preserves_first_batch_acceptances_when_later_batch_raises(
    test_client,
    monkeypatch,
):
    import hashlib

    from datetime import datetime, timezone

    from firebase_admin import exceptions as firebase_exceptions

    from app.models.push_delivery_ledger import PushDeliveryLedger
    from app.models.user_device import UserDevice
    from app.providers import push_provider as push_module

    TestingSessionLocal, event_id, job_id = prepare_one_job(
        test_client,
        "dispatcher-partial-batch-outage@example.com",
        "push_notification",
    )

    with TestingSessionLocal() as db:
        event = db.get(EmergencyEventRecord, event_id)

        assert event is not None
        assert event.user_id is not None

        for index in range(501):
            token = f"dispatcher-partial-batch-token-{index}"

            db.add(
                UserDevice(
                    user_id=event.user_id,
                    fcm_token=token,
                    token_hash=hashlib.sha256(
                        token.encode("utf-8")
                    ).hexdigest(),
                    platform="android",
                    device_name="Partial Batch Test Device",
                    is_active=True,
                )
            )

        db.commit()

    monkeypatch.setattr(
        push_module,
        "get_firebase_app",
        lambda: object(),
    )

    send_calls = 0
    first_batch_tokens = set()

    def fake_send_each(messages, app=None):
        nonlocal send_calls

        send_calls += 1

        if send_calls == 1:
            first_batch_tokens.update(
                message.fid for message in messages
            )

            return SimpleNamespace(
                responses=[
                    SimpleNamespace(
                        success=True,
                        exception=None,
                        message_id=f"dispatcher-accepted-{index}",
                    )
                    for index, _ in enumerate(messages)
                ]
            )

        raise firebase_exceptions.UnavailableError(
            "Simulated outage during second batch."
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        fake_send_each,
    )

    with TestingSessionLocal() as db:
        result = dispatcher.process_next_job(db)

        assert result is not None
        assert result.job_id == job_id
        assert result.channel == "push_notification"
        assert result.status == "RETRY"
        assert result.provider == "firebase_fcm"

        job = db.get(NotificationOutbox, job_id)

        assert job is not None
        assert job.status == "RETRY"
        assert job.next_attempt_at is not None

    assert send_calls == 2
    assert len(first_batch_tokens) == 500

    # Verify committed ledger state using a completely new session.
    with TestingSessionLocal() as db:
        accepted_count = (
            db.query(PushDeliveryLedger)
            .filter(
                PushDeliveryLedger.outbox_job_id == job_id,
                PushDeliveryLedger.status == "ACCEPTED",
            )
            .count()
        )

        assert accepted_count == 500

        persisted_job = db.get(NotificationOutbox, job_id)

        assert persisted_job is not None
        assert persisted_job.status == "RETRY"
        assert persisted_job.lease_token is None
        assert persisted_job.lease_expires_at is None
