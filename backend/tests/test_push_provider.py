
import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.user_device import UserDevice
from app.models.notification_outbox import NotificationOutbox
from app.providers import push_provider as push_module


class FakeUnregisteredError(Exception):
    pass


def create_test_user_and_event(db, email="firebase-test@example.com"):
    user = User(
        name="Firebase Test User",
        email=email,
        hashed_password="test-password-hash",
    )

    db.add(user)
    db.commit()
    db.refresh(user)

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

    return user, event


def create_device(db, user_id, token, active=True):
    device = UserDevice(
        user_id=user_id,
        fcm_token=token,
        token_hash=hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest(),
        platform="android",
        device_name="Firebase Test Device",
        is_active=active,
    )

    db.add(device)
    db.commit()
    db.refresh(device)

    return device


def successful_response():
    return SimpleNamespace(
        success=True,
        exception=None,
        message_id="firebase-message-123",
    )


def failed_response(error):
    return SimpleNamespace(
        success=False,
        exception=error,
        message_id=None,
    )


def batch_response(responses):
    return SimpleNamespace(responses=responses)


@pytest.fixture
def firebase_test_setup(test_client):
    _, TestingSessionLocal = test_client

    db = TestingSessionLocal()

    user, event = create_test_user_and_event(db)

    outbox_job = NotificationOutbox(
        emergency_event_id=event.id,
        idempotency_key=f"firebase-test-{event.id}",
        recipient_type="emergency_contact",
        recipient_key="firebase-test-recipient",
        recipient_name="SOS user",
        recipient_phone=None,
        relationship=None,
        channel="push_notification",
        priority="CRITICAL",
        message="Emergency detected.",
        status="PROCESSING",
        attempt_count=1,
        max_attempts=5,
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        lease_token="firebase-test-lease-token",
    )

    db.add(outbox_job)
    db.commit()
    db.refresh(outbox_job)

    db.info["push_test_outbox_job_id"] = outbox_job.id
    db.info["push_test_lease_token"] = outbox_job.lease_token

    yield db, user, event

    db.close()


def configure_fake_firebase(monkeypatch):
    monkeypatch.setattr(
        push_module,
        "get_firebase_app",
        lambda: object(),
    )


def test_sends_to_all_active_devices_only(
    firebase_test_setup,
    monkeypatch,
):
    db, user, event = firebase_test_setup

    active_one = create_device(
        db,
        user.id,
        "active-token-one",
    )

    active_two = create_device(
        db,
        user.id,
        "active-token-two",
    )

    inactive = create_device(
        db,
        user.id,
        "inactive-token",
        active=False,
    )

    configure_fake_firebase(monkeypatch)

    captured_batches = []

    def fake_send_each(messages, app=None):
        captured_batches.append(messages)

        return batch_response(
            [successful_response() for _ in messages]
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        fake_send_each,
    )

    provider = push_module.PushNotificationProvider()

    result = provider.send(
        outbox_job_id=db.info["push_test_outbox_job_id"],
        lease_token=db.info["push_test_lease_token"],
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
    )

    assert result.status == "sent"
    assert result.success_count == 2
    assert result.failure_count == 0

    assert len(captured_batches) == 1

    sent_tokens = {
        message.token
        for message in captured_batches[0]
    }

    assert sent_tokens == {
        active_one.fcm_token,
        active_two.fcm_token,
    }

    assert inactive.fcm_token not in sent_tokens


def test_splits_more_than_500_devices_into_batches(
    firebase_test_setup,
    monkeypatch,
):
    db, user, event = firebase_test_setup

    for index in range(501):
        create_device(
            db,
            user.id,
            f"batch-token-{index}",
        )

    configure_fake_firebase(monkeypatch)

    batch_sizes = []

    def fake_send_each(messages, app=None):
        batch_sizes.append(len(messages))

        return batch_response(
            [successful_response() for _ in messages]
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        fake_send_each,
    )

    provider = push_module.PushNotificationProvider()

    result = provider.send(
        outbox_job_id=db.info["push_test_outbox_job_id"],
        lease_token=db.info["push_test_lease_token"],
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
    )

    assert result.status == "sent"
    assert result.success_count == 501
    assert result.failure_count == 0
    assert batch_sizes == [500, 1]


def test_invalid_tokens_are_deactivated_without_commit(
    firebase_test_setup,
    monkeypatch,
):
    db, user, event = firebase_test_setup

    invalid_device = create_device(
        db,
        user.id,
        "invalid-token",
    )

    configure_fake_firebase(monkeypatch)

    monkeypatch.setattr(
        push_module.messaging,
        "UnregisteredError",
        FakeUnregisteredError,
    )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        lambda messages, app=None: batch_response(
            [
                failed_response(
                    FakeUnregisteredError("Token is invalid.")
                )
                for _ in messages
            ]
        ),
    )

    def forbidden_commit():
        raise AssertionError(
            "Push provider must not commit the database session."
        )

    monkeypatch.setattr(
        db,
        "commit",
        forbidden_commit,
    )

    provider = push_module.PushNotificationProvider()

    result = provider.send(
        outbox_job_id=db.info["push_test_outbox_job_id"],
        lease_token=db.info["push_test_lease_token"],
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
    )

    assert result.status == "failed"
    assert result.success_count == 0
    assert result.failure_count == 1

    db.refresh(invalid_device)

    assert invalid_device.is_active is False

    # The provider flushed the change but did not commit it.
    db.rollback()


def test_partial_failure_returns_retry_and_deactivates_invalid_token(
    firebase_test_setup,
    monkeypatch,
):
    db, user, event = firebase_test_setup

    valid_device = create_device(
        db,
        user.id,
        "valid-token",
    )

    invalid_device = create_device(
        db,
        user.id,
        "invalid-token-partial",
    )

    temporary_device = create_device(
        db,
        user.id,
        "temporary-failure-token",
    )

    configure_fake_firebase(monkeypatch)

    monkeypatch.setattr(
        push_module.messaging,
        "UnregisteredError",
        FakeUnregisteredError,
    )

    def fake_send_each(messages, app=None):
        return batch_response(
            [
                successful_response(),
                failed_response(
                    FakeUnregisteredError("Token is invalid.")
                ),
                failed_response(
                    RuntimeError("Temporary provider failure.")
                ),
            ]
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        fake_send_each,
    )

    provider = push_module.PushNotificationProvider()

    result = provider.send(
        outbox_job_id=db.info["push_test_outbox_job_id"],
        lease_token=db.info["push_test_lease_token"],
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
    )

    assert result.status == "retry"
    assert result.success_count == 1
    assert result.failure_count == 2

    db.refresh(valid_device)
    db.refresh(invalid_device)
    db.refresh(temporary_device)

    assert valid_device.is_active is True
    assert invalid_device.is_active is False
    assert temporary_device.is_active is True

    db.rollback()


def test_no_active_devices_returns_retry(
    firebase_test_setup,
    monkeypatch,
):
    db, user, event = firebase_test_setup

    create_device(
        db,
        user.id,
        "inactive-only-token",
        active=False,
    )

    configure_fake_firebase(monkeypatch)

    def unexpected_send(*args, **kwargs):
        raise AssertionError(
            "Firebase must not be called without active devices."
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        unexpected_send,
    )

    provider = push_module.PushNotificationProvider()

    result = provider.send(
        outbox_job_id=db.info["push_test_outbox_job_id"],
        lease_token=db.info["push_test_lease_token"],
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
    )

    assert result.status == "retry"
    assert result.success_count == 0
    assert result.failure_count == 0


def test_firebase_request_exception_is_wrapped(
    firebase_test_setup,
    monkeypatch,
):
    db, user, event = firebase_test_setup

    create_device(
        db,
        user.id,
        "request-failure-token",
    )

    configure_fake_firebase(monkeypatch)

    def failing_send_each(messages, app=None):
        raise RuntimeError("Simulated Firebase outage.")

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        failing_send_each,
    )

    provider = push_module.PushNotificationProvider()

    with pytest.raises(
        RuntimeError,
        match="Firebase push delivery request failed.",
    ) as error:
        provider.send(
            outbox_job_id=db.info["push_test_outbox_job_id"],
            lease_token=db.info["push_test_lease_token"],
            db=db,
            user_id=user.id,
            event_id=event.id,
            recipient_name="SOS user",
            message="Emergency detected.",
        )

    assert isinstance(error.value.__cause__, RuntimeError)


from firebase_admin import exceptions as firebase_exceptions

from app.providers.push_provider import (
    PushProviderPermanentError,
    PushProviderRetryableError,
)


@pytest.mark.parametrize(
    ("error_type", "expected_exception"),
    [
        (
            firebase_exceptions.PermissionDeniedError,
            PushProviderPermanentError,
        ),
        (
            firebase_exceptions.UnauthenticatedError,
            PushProviderPermanentError,
        ),
        (
            firebase_exceptions.InvalidArgumentError,
            PushProviderPermanentError,
        ),
        (
            firebase_exceptions.ResourceExhaustedError,
            PushProviderRetryableError,
        ),
        (
            firebase_exceptions.UnavailableError,
            PushProviderRetryableError,
        ),
        (
            firebase_exceptions.DeadlineExceededError,
            PushProviderRetryableError,
        ),
    ],
)
def test_batch_firebase_errors_are_classified(
    firebase_test_setup,
    monkeypatch,
    error_type,
    expected_exception,
):
    db, user, event = firebase_test_setup

    create_device(
        db,
        user.id,
        "classified-error-token",
    )

    configure_fake_firebase(monkeypatch)

    def failing_send_each(messages, app=None):
        raise error_type("Simulated Firebase error.")

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        failing_send_each,
    )

    provider = push_module.PushNotificationProvider()

    with pytest.raises(expected_exception):
        provider.send(
            outbox_job_id=db.info["push_test_outbox_job_id"],
            lease_token=db.info["push_test_lease_token"],
            db=db,
            user_id=user.id,
            event_id=event.id,
            recipient_name="SOS user",
            message="Emergency detected.",
        )


@pytest.mark.parametrize(
    ("error_type", "expected_status"),
    [
        (
            firebase_exceptions.PermissionDeniedError,
            "failed",
        ),
        (
            firebase_exceptions.InvalidArgumentError,
            "failed",
        ),
        (
            firebase_exceptions.ResourceExhaustedError,
            "retry",
        ),
        (
            firebase_exceptions.UnavailableError,
            "retry",
        ),
    ],
)
def test_individual_firebase_errors_are_classified(
    firebase_test_setup,
    monkeypatch,
    error_type,
    expected_status,
):
    db, user, event = firebase_test_setup

    device = create_device(
        db,
        user.id,
        "individual-classification-token",
    )

    configure_fake_firebase(monkeypatch)

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        lambda messages, app=None: batch_response(
            [
                failed_response(
                    error_type("Simulated device failure.")
                )
                for _ in messages
            ]
        ),
    )

    provider = push_module.PushNotificationProvider()

    result = provider.send(
        outbox_job_id=db.info["push_test_outbox_job_id"],
        lease_token=db.info["push_test_lease_token"],
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
    )

    assert result.status == expected_status

    db.refresh(device)

    # Only confirmed unregistered tokens are deactivated.
    assert device.is_active is True

    db.rollback()


def test_transient_failure_takes_priority_over_permanent_failure(
    firebase_test_setup,
    monkeypatch,
):
    from types import SimpleNamespace

    db, user, event = firebase_test_setup

    create_device(db, user.id, "mixed-success-token")
    create_device(db, user.id, "mixed-permanent-token")
    create_device(db, user.id, "mixed-transient-token")

    configure_fake_firebase(monkeypatch)

    def mixed_send_each(messages, app=None):
        return SimpleNamespace(
            responses=[
                SimpleNamespace(
                    success=True,
                    exception=None,
                ),
                SimpleNamespace(
                    success=False,
                    exception=firebase_exceptions.PermissionDeniedError(
                        "Permission denied."
                    ),
                ),
                SimpleNamespace(
                    success=False,
                    exception=firebase_exceptions.UnavailableError(
                        "Temporarily unavailable."
                    ),
                ),
            ]
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        mixed_send_each,
    )

    provider = push_module.PushNotificationProvider()

    result = provider.send(
        outbox_job_id=db.info["push_test_outbox_job_id"],
        lease_token=db.info["push_test_lease_token"],
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
    )

    assert result.status == "retry"
    assert result.success_count == 1
    assert result.failure_count == 2

    db.rollback()
