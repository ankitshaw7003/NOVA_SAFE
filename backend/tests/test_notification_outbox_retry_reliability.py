from datetime import timedelta

import pytest

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.notification_outbox import NotificationOutbox
from app.services.emergency_alert_service import EmergencyAlert
from app.services.notification_outbox_service import (
    enqueue_emergency_alerts,
)
from app.services.notification_outbox_worker import (
    claim_next_job,
    schedule_job_retry,
    utc_now,
)


TEST_PASSWORD = "SecureTestPassword123"


def prepare_retry_jobs(test_client, email):
    client, TestingSessionLocal = test_client

    response = client.post(
        "/api/auth/register",
        json={
            "name": "Retry Reliability User",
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
            recipient_name="Retry Test Contact",
            recipient_phone="+919876543210",
            relationship="Family",
            message="NOVA SAFE retry reliability test.",
        )

        jobs = enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event.id,
        )

        assert len(jobs) == 3

    return TestingSessionLocal


@pytest.mark.parametrize(
    "initial_status",
    ["PENDING", "RETRY"],
)
def test_due_exhausted_jobs_become_failed(
    test_client,
    initial_status,
):
    TestingSessionLocal = prepare_retry_jobs(
        test_client,
        f"retry-exhausted-{initial_status.lower()}@example.com",
    )

    with TestingSessionLocal() as db:
        job = (
            db.query(NotificationOutbox)
            .filter(NotificationOutbox.status == "PENDING")
            .order_by(NotificationOutbox.id.asc())
            .first()
        )

        assert job is not None

        job.status = initial_status
        job.attempt_count = job.max_attempts
        job.lease_token = None
        job.lease_expires_at = None

        if initial_status == "RETRY":
            job.next_attempt_at = (
                utc_now() - timedelta(seconds=10)
            )
        else:
            job.next_attempt_at = None

        db.commit()

        exhausted_job_id = job.id

        another_job = claim_next_job(db)

        assert another_job is not None
        assert another_job.id != exhausted_job_id

        db.refresh(job)

        assert job.status == "FAILED"
        assert job.lease_token is None
        assert job.lease_expires_at is None
        assert job.next_attempt_at is None
        assert job.last_error is not None


def test_future_retry_is_not_claimed_or_failed(
    test_client,
):
    TestingSessionLocal = prepare_retry_jobs(
        test_client,
        "retry-future@example.com",
    )

    with TestingSessionLocal() as db:
        job = (
            db.query(NotificationOutbox)
            .filter(NotificationOutbox.status == "PENDING")
            .order_by(NotificationOutbox.id.asc())
            .first()
        )

        assert job is not None

        job.status = "RETRY"
        job.attempt_count = job.max_attempts
        job.next_attempt_at = (
            utc_now() + timedelta(hours=1)
        )

        db.commit()

        retry_job_id = job.id

        another_job = claim_next_job(db)

        assert another_job is not None
        assert another_job.id != retry_job_id

        db.refresh(job)

        assert job.status == "RETRY"
        assert job.attempt_count == job.max_attempts
        assert job.next_attempt_at is not None
        assert job.next_attempt_at > utc_now()
        assert job.lease_token is None


def test_exponential_retry_delay_respects_maximum(
    test_client,
):
    TestingSessionLocal = prepare_retry_jobs(
        test_client,
        "retry-backoff-cap@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)

        assert job is not None
        assert job.attempt_count == 1

        job.lease_expires_at = (
            utc_now() - timedelta(seconds=10)
        )
        db.commit()

        recovered = claim_next_job(db)

        assert recovered is not None
        assert recovered.id == job.id
        assert recovered.attempt_count == 2

        before_retry = utc_now()

        updated = schedule_job_retry(
            db=db,
            job_id=recovered.id,
            error_message="Backoff cap test",
            base_delay_seconds=60,
            max_delay_seconds=90,
            lease_token=recovered.lease_token,
        )

        assert updated is True

        db.refresh(recovered)

        assert recovered.status == "RETRY"
        assert recovered.next_attempt_at is not None

        expected_minimum = (
            before_retry + timedelta(seconds=89)
        )
        expected_maximum = (
            before_retry + timedelta(seconds=91)
        )

        assert (
            expected_minimum
            <= recovered.next_attempt_at
            <= expected_maximum
        )
