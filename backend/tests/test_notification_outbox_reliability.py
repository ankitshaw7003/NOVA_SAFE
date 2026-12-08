from datetime import timedelta

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.notification_outbox import NotificationOutbox
from app.services.emergency_alert_service import EmergencyAlert
from app.services.notification_outbox_service import (
    enqueue_emergency_alerts,
)
from app.services.notification_outbox_worker import (
    claim_next_job,
    mark_job_failed,
    mark_job_sent,
    schedule_job_retry,
    utc_now,
)


TEST_PASSWORD = "SecureTestPassword123"


def prepare_reliability_jobs(test_client, email):
    client, TestingSessionLocal = test_client

    response = client.post(
        "/api/auth/register",
        json={
            "name": "Outbox Reliability User",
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
            recipient_name="Reliability Test Contact",
            recipient_phone="+919876543210",
            relationship="Family",
            message="NOVA SAFE reliability test alert.",
        )

        jobs = enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        assert len(jobs) == 3

    return TestingSessionLocal


def expire_job_lease(db, job):
    job.lease_expires_at = (
        utc_now() - timedelta(seconds=10)
    )
    db.commit()


def test_expired_worker_lease_is_recovered_with_new_token(
    test_client,
):
    TestingSessionLocal = prepare_reliability_jobs(
        test_client,
        "reliability-recovery@example.com",
    )

    with TestingSessionLocal() as db:
        first = claim_next_job(db)

        assert first is not None
        assert first.status == "PROCESSING"
        assert first.attempt_count == 1

        original_token = first.lease_token

        assert original_token is not None

        expire_job_lease(db, first)

        recovered = claim_next_job(db)

        assert recovered is not None
        assert recovered.id == first.id
        assert recovered.status == "PROCESSING"
        assert recovered.attempt_count == 2

        assert recovered.lease_token is not None
        assert recovered.lease_token != original_token

        assert recovered.lease_expires_at is not None
        assert recovered.lease_expires_at > utc_now()


def test_expired_lease_with_exhausted_attempts_becomes_failed(
    test_client,
):
    TestingSessionLocal = prepare_reliability_jobs(
        test_client,
        "reliability-exhausted@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)

        assert job is not None

        job.max_attempts = job.attempt_count

        expire_job_lease(db, job)

        next_job = claim_next_job(db)

        assert next_job is not None
        assert next_job.id != job.id

        db.refresh(job)

        assert job.status == "FAILED"
        assert job.lease_token is None
        assert job.lease_expires_at is None
        assert job.last_error is not None
        assert "exhausted" in job.last_error.lower()
        assert job.next_attempt_at is None


def test_previous_worker_cannot_modify_reclaimed_job(
    test_client,
):
    TestingSessionLocal = prepare_reliability_jobs(
        test_client,
        "reliability-stale-token@example.com",
    )

    with TestingSessionLocal() as db:
        first = claim_next_job(db)

        assert first is not None

        old_token = first.lease_token

        assert old_token is not None

        expire_job_lease(db, first)

        recovered = claim_next_job(db)

        assert recovered is not None
        assert recovered.id == first.id

        new_token = recovered.lease_token

        assert new_token is not None
        assert new_token != old_token

        assert mark_job_sent(
            db=db,
            job_id=recovered.id,
            provider="stale_worker_provider",
            lease_token=old_token,
        ) is False

        assert schedule_job_retry(
            db=db,
            job_id=recovered.id,
            error_message="Stale worker retry attempt",
            lease_token=old_token,
        ) is False

        assert mark_job_failed(
            db=db,
            job_id=recovered.id,
            error_message="Stale worker failure attempt",
            lease_token=old_token,
        ) is False

        db.refresh(recovered)

        assert recovered.status == "PROCESSING"
        assert recovered.lease_token == new_token
        assert recovered.attempt_count == 2
        assert recovered.provider is None
        assert recovered.last_error is None
