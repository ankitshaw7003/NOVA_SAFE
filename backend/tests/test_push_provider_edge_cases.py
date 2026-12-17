from app.models.notification_outbox import NotificationOutbox
from datetime import datetime, timedelta, timezone
import hashlib
from types import SimpleNamespace

import pytest

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.user_device import UserDevice
from app.providers import push_provider as push_module
from app.providers.push_provider import PushProviderRetryableError


def create_user_and_event(db):
    user = User(
        name="Push Edge Case User",
        email="push-edge-case@example.com",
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


def create_active_device(db, user_id):
    token = "push-edge-case-token"

    device = UserDevice(
        user_id=user_id,
        fcm_token=token,
        token_hash=hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest(),
        platform="android",
        device_name="Edge Case Device",
        is_active=True,
    )

    db.add(device)
    db.commit()
    db.refresh(device)

    return device


@pytest.fixture
def edge_case_setup(test_client):
    _, TestingSessionLocal = test_client

    db = TestingSessionLocal()
    user, event = create_user_and_event(db)
    device = create_active_device(db, user.id)

    yield db, user, event, device

    db.close()


def configure_fake_firebase(monkeypatch):
    monkeypatch.setattr(
        push_module,
        "get_firebase_app",
        lambda: object(),
    )


def invoke_provider(db, user, event):
    job = NotificationOutbox(
        emergency_event_id=event.id,
        idempotency_key=f"push-edge-test-{event.id}",
        recipient_type="emergency_contact",
        recipient_key="edge-test-recipient",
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
        lease_token="edge-test-lease",
    )

    db.add(job)
    db.commit()
    db.refresh(job)

    return push_module.PushNotificationProvider().send(
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
        outbox_job_id=job.id,
        lease_token=job.lease_token,
    )

@pytest.mark.parametrize(
    "malformed_response",
    [
        None,
        SimpleNamespace(),
        SimpleNamespace(responses=None),
        SimpleNamespace(responses="not-a-response-list"),
    ],
    ids=[
        "response-is-none",
        "responses-attribute-missing",
        "responses-is-none",
        "responses-is-string",
    ],
)
def test_malformed_batch_response_is_retryable(
    edge_case_setup,
    monkeypatch,
    malformed_response,
):
    db, user, event, _ = edge_case_setup
    configure_fake_firebase(monkeypatch)

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        lambda messages, app=None: malformed_response,
    )

    with pytest.raises(PushProviderRetryableError):
        invoke_provider(db, user, event)

    db.rollback()


@pytest.mark.parametrize(
    "responses",
    [
        [],
        [
            SimpleNamespace(
                success=True,
                exception=None,
            ),
            SimpleNamespace(
                success=True,
                exception=None,
            ),
        ],
    ],
    ids=[
        "missing-item-response",
        "extra-item-responses",
    ],
)
def test_response_count_mismatch_is_retryable(
    edge_case_setup,
    monkeypatch,
    responses,
):
    db, user, event, _ = edge_case_setup
    configure_fake_firebase(monkeypatch)

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        lambda messages, app=None: SimpleNamespace(
            responses=responses
        ),
    )

    with pytest.raises(
        PushProviderRetryableError,
        match="unexpected response count",
    ):
        invoke_provider(db, user, event)

    db.rollback()


def test_malformed_item_response_is_retryable(
    edge_case_setup,
    monkeypatch,
):
    db, user, event, _ = edge_case_setup
    configure_fake_firebase(monkeypatch)

    malformed_item = SimpleNamespace(
        exception=None,
    )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        lambda messages, app=None: SimpleNamespace(
            responses=[malformed_item]
        ),
    )

    with pytest.raises(PushProviderRetryableError):
        invoke_provider(db, user, event)

    db.rollback()


def test_missing_error_on_failed_item_is_treated_as_retryable(
    edge_case_setup,
    monkeypatch,
):
    db, user, event, _ = edge_case_setup
    configure_fake_firebase(monkeypatch)

    failed_item_without_error = SimpleNamespace(
        success=False,
        exception=None,
    )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        lambda messages, app=None: SimpleNamespace(
            responses=[failed_item_without_error]
        ),
    )

    result = invoke_provider(db, user, event)

    assert result.status == "retry"
    assert result.success_count == 0
    assert result.failure_count == 1

    db.rollback()


def test_successful_first_batch_and_failed_second_batch_is_retryable(
    edge_case_setup,
    monkeypatch,
):
    db, user, event, _ = edge_case_setup

    for index in range(500):
        token = f"extra-batch-token-{index}"
        device = UserDevice(
            user_id=user.id,
            fcm_token=token,
            token_hash=hashlib.sha256(
                token.encode("utf-8")
            ).hexdigest(),
            platform="android",
            device_name="Batch Edge Case Device",
            is_active=True,
        )
        db.add(device)

    db.commit()

    configure_fake_firebase(monkeypatch)

    call_count = 0

    def fake_send_each(messages, app=None):
        nonlocal call_count
        call_count += 1

        if call_count == 1:
            return SimpleNamespace(
                responses=[
                    SimpleNamespace(
                        success=True,
                        exception=None,
                    )
                    for _ in messages
                ]
            )

        raise RuntimeError("Simulated second-batch outage.")

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        fake_send_each,
    )

    with pytest.raises(
        PushProviderRetryableError,
        match="Firebase push delivery request failed",
    ):
        invoke_provider(db, user, event)

    assert call_count == 2

    db.rollback()
