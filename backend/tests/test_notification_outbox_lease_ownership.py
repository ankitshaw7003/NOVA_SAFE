from datetime import timedelta

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.services.emergency_alert_service import EmergencyAlert
from app.services.notification_outbox_service import (
    enqueue_emergency_alerts,
)
from app.services.notification_outbox_worker import (
    claim_next_job,
    extend_job_lease,
    mark_job_failed,
    mark_job_sent,
    schedule_job_retry,
    utc_now,
)


TEST_PASSWORD = "SecureTestPassword123"


def prepare_lease_test(test_client, email):
    client, TestingSessionLocal = test_client

    response = client.post(
        "/api/auth/register",
        json={
            "name": "Lease Ownership Test User",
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
        recipient_name="Lease Test Contact",
        recipient_phone="+919876543210",
        relationship="Family",
        message="NOVA SAFE lease ownership test.",
    )

    with TestingSessionLocal() as db:
        jobs = enqueue_emergency_alerts(
            [alert],
            db,
            event_id,
        )

        assert len(jobs) == 3

    return TestingSessionLocal


def test_expired_lease_owner_cannot_modify_job(test_client):
    TestingSessionLocal = prepare_lease_test(
        test_client,
        "lease-expired-owner@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)
        assert job is not None

        old_token = job.lease_token
        assert old_token is not None

        job.lease_expires_at = (
            utc_now() - timedelta(seconds=10)
        )
        db.commit()

        assert extend_job_lease(
            db,
            job.id,
            lease_seconds=300,
            lease_token=old_token,
        ) is False

        assert mark_job_sent(
            db,
            job.id,
            provider="test_provider",
            provider_message_id="expired-owner-message",
            lease_token=old_token,
        ) is False

        assert schedule_job_retry(
            db,
            job.id,
            "Expired worker retry attempt",
            lease_token=old_token,
        ) is False

        assert mark_job_failed(
            db,
            job.id,
            "Expired worker failure attempt",
            lease_token=old_token,
        ) is False

        db.refresh(job)

        assert job.status == "PROCESSING"
        assert job.lease_token == old_token
        assert job.lease_expires_at <= utc_now()


def test_reclaimed_job_rejects_previous_worker_token(test_client):
    TestingSessionLocal = prepare_lease_test(
        test_client,
        "lease-reclaimed-owner@example.com",
    )

    with TestingSessionLocal() as db:
        first = claim_next_job(db)
        assert first is not None

        first_token = first.lease_token
        assert first_token is not None

        first.lease_expires_at = (
            utc_now() - timedelta(seconds=10)
        )
        db.commit()

        recovered = claim_next_job(db)

        assert recovered is not None
        assert recovered.id == first.id
        assert recovered.status == "PROCESSING"
        assert recovered.attempt_count == 2

        second_token = recovered.lease_token

        assert second_token is not None
        assert second_token != first_token

        assert extend_job_lease(
            db,
            recovered.id,
            lease_seconds=300,
            lease_token=first_token,
        ) is False

        assert mark_job_sent(
            db,
            recovered.id,
            provider="test_provider",
            provider_message_id="stale-worker-message",
            lease_token=first_token,
        ) is False

        assert schedule_job_retry(
            db,
            recovered.id,
            "Stale worker retry attempt",
            lease_token=first_token,
        ) is False

        assert mark_job_failed(
            db,
            recovered.id,
            "Stale worker failure attempt",
            lease_token=first_token,
        ) is False

        db.refresh(recovered)

        assert recovered.status == "PROCESSING"
        assert recovered.lease_token == second_token

        assert mark_job_sent(
            db,
            recovered.id,
            provider="test_provider",
            provider_message_id="current-worker-message",
            lease_token=second_token,
        ) is True

        db.refresh(recovered)

        assert recovered.status == "SENT"
        assert recovered.provider == "test_provider"
        assert (
            recovered.provider_message_id
            == "current-worker-message"
        )
        assert recovered.lease_token is None
        assert recovered.lease_expires_at is None
