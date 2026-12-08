from sqlalchemy.exc import OperationalError

from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.notification_outbox import NotificationOutbox
from app.services.emergency_alert_service import EmergencyAlert
from app.services.notification_outbox_service import (
    enqueue_emergency_alerts,
)
from app.services.notification_outbox_worker import (
    claim_next_job,
    extend_job_lease,
    mark_job_delivered,
    mark_job_failed,
    mark_job_sent,
    schedule_job_retry,
)


TEST_PASSWORD = "SecureTestPassword123"


def prepare_job(test_client, email):
    client, TestingSessionLocal = test_client

    response = client.post(
        "/api/auth/register",
        json={
            "name": "Database Failure Test User",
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
            recipient_name="Test Contact",
            recipient_phone="+919876543210",
            relationship="Family",
            message="NOVA SAFE database failure test.",
        )

        jobs = enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event.id,
        )

        assert jobs

    return TestingSessionLocal, jobs[0].id


def install_commit_failure(db, monkeypatch):
    rollback_count = {"value": 0}
    original_rollback = db.rollback

    def failing_commit():
        raise OperationalError(
            "UPDATE notification_outbox",
            {},
            Exception("Simulated commit failure"),
        )

    def tracked_rollback():
        rollback_count["value"] += 1
        return original_rollback()

    monkeypatch.setattr(db, "commit", failing_commit)
    monkeypatch.setattr(db, "rollback", tracked_rollback)

    return rollback_count


def assert_database_failure_was_rolled_back(
    db,
    rollback_count,
):
    assert rollback_count["value"] == 1

    # A successful query after rollback proves the session
    # is usable again.
    assert db.query(NotificationOutbox).count() > 0


def test_extend_job_lease_rolls_back_commit_failure(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, job_id = prepare_job(
        test_client,
        "worker-db-extend@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)
        assert job is not None
        assert job.id == job_id

        rollback_count = install_commit_failure(
            db,
            monkeypatch,
        )

        try:
            extend_job_lease(
                db,
                job.id,
                lease_seconds=300,
                lease_token=job.lease_token,
            )
        except OperationalError:
            pass
        else:
            raise AssertionError(
                "Expected database commit failure."
            )

        assert_database_failure_was_rolled_back(
            db,
            rollback_count,
        )

        db.refresh(job)
        assert job.status == "PROCESSING"


def test_mark_job_sent_rolls_back_commit_failure(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, job_id = prepare_job(
        test_client,
        "worker-db-sent@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)
        assert job is not None
        assert job.id == job_id

        rollback_count = install_commit_failure(
            db,
            monkeypatch,
        )

        try:
            mark_job_sent(
                db,
                job.id,
                provider="test_provider",
                lease_token=job.lease_token,
            )
        except OperationalError:
            pass
        else:
            raise AssertionError(
                "Expected database commit failure."
            )

        assert_database_failure_was_rolled_back(
            db,
            rollback_count,
        )

        db.refresh(job)
        assert job.status == "PROCESSING"


def test_mark_job_delivered_rolls_back_commit_failure(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, job_id = prepare_job(
        test_client,
        "worker-db-delivered@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)
        assert job is not None

        assert mark_job_sent(
            db,
            job.id,
            provider="test_provider",
            lease_token=job.lease_token,
        ) is True

        rollback_count = install_commit_failure(
            db,
            monkeypatch,
        )

        try:
            mark_job_delivered(
                db,
                job.id,
                provider_message_id="delivery-123",
            )
        except OperationalError:
            pass
        else:
            raise AssertionError(
                "Expected database commit failure."
            )

        assert_database_failure_was_rolled_back(
            db,
            rollback_count,
        )

        db.refresh(job)
        assert job.status == "SENT"


def test_schedule_job_retry_rolls_back_commit_failure(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, job_id = prepare_job(
        test_client,
        "worker-db-retry@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)
        assert job is not None

        rollback_count = install_commit_failure(
            db,
            monkeypatch,
        )

        try:
            schedule_job_retry(
                db,
                job.id,
                "Temporary provider failure",
                lease_token=job.lease_token,
            )
        except OperationalError:
            pass
        else:
            raise AssertionError(
                "Expected database commit failure."
            )

        assert_database_failure_was_rolled_back(
            db,
            rollback_count,
        )

        db.refresh(job)
        assert job.status == "PROCESSING"


def test_mark_job_failed_rolls_back_commit_failure(
    test_client,
    monkeypatch,
):
    TestingSessionLocal, job_id = prepare_job(
        test_client,
        "worker-db-failed@example.com",
    )

    with TestingSessionLocal() as db:
        job = claim_next_job(db)
        assert job is not None

        rollback_count = install_commit_failure(
            db,
            monkeypatch,
        )

        try:
            mark_job_failed(
                db,
                job.id,
                "Invalid notification",
                lease_token=job.lease_token,
            )
        except OperationalError:
            pass
        else:
            raise AssertionError(
                "Expected database commit failure."
            )

        assert_database_failure_was_rolled_back(
            db,
            rollback_count,
        )

        db.refresh(job)
        assert job.status == "PROCESSING"
