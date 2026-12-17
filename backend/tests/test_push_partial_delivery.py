import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.notification_outbox import NotificationOutbox
from app.models.push_delivery_ledger import PushDeliveryLedger
from app.models.user_device import UserDevice
from app.providers import push_provider as push_module


def create_test_user_and_event(db):
    user = User(
        name="Partial Delivery Test User",
        email="partial-delivery-test@example.com",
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


def create_device(db, user_id, token):
    device = UserDevice(
        user_id=user_id,
        fcm_token=token,
        token_hash=hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest(),
        platform="android",
        device_name="Partial Delivery Test Device",
        is_active=True,
    )

    db.add(device)
    return device


def create_leased_outbox_job(db, event_id):
    lease_token = hashlib.sha256(
        b"partial-delivery-test-lease"
    ).hexdigest()

    job = NotificationOutbox(
        emergency_event_id=event_id,
        idempotency_key=hashlib.sha256(
            b"partial-delivery-test-outbox"
        ).hexdigest(),
        recipient_type="user",
        recipient_key=hashlib.sha256(
            b"partial-delivery-test-recipient"
        ).hexdigest(),
        recipient_name="SOS user",
        channel="push_notification",
        priority="HIGH",
        message="Emergency detected.",
        status="PROCESSING",
        attempt_count=1,
        max_attempts=5,
        lease_token=lease_token,
        lease_expires_at=datetime.now(timezone.utc)
        + timedelta(minutes=5),
    )

    db.add(job)
    db.commit()
    db.refresh(job)

    return job


@pytest.fixture
def partial_delivery_setup(test_client):
    _, TestingSessionLocal = test_client

    db = TestingSessionLocal()

    user, event = create_test_user_and_event(db)

    for index in range(501):
        create_device(
            db,
            user.id,
            f"partial-delivery-token-{index}",
        )

    db.commit()

    job = create_leased_outbox_job(
        db=db,
        event_id=event.id,
    )

    yield db, user, event, job

    db.close()


def make_batch_response(messages, success):
    return type(
        "FakeBatchResponse",
        (),
        {
            "responses": [
                type(
                    "FakeSendResponse",
                    (),
                    {
                        "success": success,
                        "exception": (
                            None
                            if success
                            else RuntimeError(
                                "Simulated temporary provider failure."
                            )
                        ),
                        "message_id": (
                            f"fake-message-{index}"
                            if success
                            else None
                        ),
                    },
                )()
                for index, _ in enumerate(messages)
            ]
        },
    )()


def test_retry_skips_devices_from_previously_successful_batch(
    partial_delivery_setup,
    monkeypatch,
):
    db, user, event, job = partial_delivery_setup

    monkeypatch.setattr(
        push_module,
        "get_firebase_app",
        lambda: object(),
    )

    accepted_tokens_first_attempt = set()
    accepted_tokens_retry = set()

    send_calls = 0

    def fake_send_each(messages, app=None):
        nonlocal send_calls

        tokens = {
            message.token
            for message in messages
        }

        if send_calls == 0:
            send_calls += 1

            # Firebase accepts the first 500-device batch.
            accepted_tokens_first_attempt.update(tokens)

            return make_batch_response(
                messages=messages,
                success=True,
            )

        if send_calls == 1:
            send_calls += 1

            # The remaining device temporarily fails.
            return make_batch_response(
                messages=messages,
                success=False,
            )

        # Retry should only include the device not previously accepted.
        accepted_tokens_retry.update(tokens)

        return make_batch_response(
            messages=messages,
            success=True,
        )

    monkeypatch.setattr(
        push_module.messaging,
        "send_each",
        fake_send_each,
    )

    provider = push_module.PushNotificationProvider()

    first_result = provider.send(
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
        outbox_job_id=job.id,
        lease_token=job.lease_token,
    )

    assert first_result.status == "retry"
    assert first_result.success_count == 500
    assert first_result.failure_count == 1

    accepted_ledger_count = db.query(
        PushDeliveryLedger
    ).filter(
        PushDeliveryLedger.outbox_job_id == job.id,
        PushDeliveryLedger.status == "ACCEPTED",
    ).count()

    assert accepted_ledger_count == 500

    # Persist the provider's confirmed outcomes before retrying.
    db.commit()

    retry_result = provider.send(
        db=db,
        user_id=user.id,
        event_id=event.id,
        recipient_name="SOS user",
        message="Emergency detected.",
        outbox_job_id=job.id,
        lease_token=job.lease_token,
    )

    assert retry_result.status == "sent"
    assert retry_result.success_count == 501
    assert retry_result.failure_count == 0

    # Previously accepted devices must not be sent again.
    assert len(accepted_tokens_first_attempt) == 500
    assert len(accepted_tokens_retry) == 1
    assert accepted_tokens_first_attempt.isdisjoint(
        accepted_tokens_retry
    )

    final_ledger_count = db.query(
        PushDeliveryLedger
    ).filter(
        PushDeliveryLedger.outbox_job_id == job.id,
        PushDeliveryLedger.status == "ACCEPTED",
    ).count()

    assert final_ledger_count == 501
