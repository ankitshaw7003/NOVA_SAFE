from app.models import User
from app.models.emergency_event import EmergencyEventRecord
from app.models.emergency_alert_dispatch import EmergencyAlertDispatch
from app.models.notification_outbox import NotificationOutbox
from app.services.emergency_alert_service import EmergencyAlert
from app.services.notification_outbox_service import (
    enqueue_emergency_alerts,
)


TEST_PASSWORD = "SecureTestPassword123"


def create_user(client, name, email):
    response = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 201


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


def create_alert(
    phone="+919876543210",
    name="Emergency Contact",
):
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
        recipient_name=name,
        recipient_phone=phone,
        relationship="Family",
        message="NOVA SAFE emergency test alert.",
    )


def prepare_outbox(test_client, email):
    client, TestingSessionLocal = test_client

    create_user(
        client,
        "Outbox Test User",
        email,
    )

    event_id = create_event(
        TestingSessionLocal,
        email,
    )

    return TestingSessionLocal, event_id


def test_enqueue_creates_three_pending_jobs(test_client):
    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-first@example.com",
    )

    alert = create_alert()

    with TestingSessionLocal() as db:
        jobs = enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        assert len(jobs) == 3

        assert {
            job.channel for job in jobs
        } == {
            "sms",
            "voice_call",
            "push_notification",
        }

        assert all(
            job.status == "PENDING"
            for job in jobs
        )

        assert all(
            job.attempt_count == 0
            for job in jobs
        )

        assert all(
            job.max_attempts == 5
            for job in jobs
        )

        assert all(
            job.idempotency_key
            for job in jobs
        )

        assert all(
            job.message == alert.message
            for job in jobs
        )

        assert (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id
                == event_id
            )
            .count()
            == 3
        )


def test_duplicate_enqueue_does_not_create_duplicate_jobs(
    test_client,
):
    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-duplicate@example.com",
    )

    alert = create_alert()

    with TestingSessionLocal() as db:
        first = enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        second = enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        assert len(first) == 3
        assert len(second) == 3

        assert {
            job.id for job in first
        } == {
            job.id for job in second
        }

        assert (
            db.query(NotificationOutbox)
            .filter(
                NotificationOutbox.emergency_event_id
                == event_id
            )
            .count()
            == 3
        )


def test_different_recipients_create_independent_jobs(
    test_client,
):
    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-recipients@example.com",
    )

    alerts = [
        create_alert(
            "+919876543210",
            "First Contact",
        ),
        create_alert(
            "+919876543211",
            "Second Contact",
        ),
    ]

    with TestingSessionLocal() as db:
        jobs = enqueue_emergency_alerts(
            alerts=alerts,
            db=db,
            emergency_event_id=event_id,
        )

        assert len(jobs) == 5

        assert len({
            job.idempotency_key
            for job in jobs
        }) == 5

        assert len({
            job.recipient_key
            for job in jobs
        }) == 3

        assert sum(
            job.channel == "push_notification"
            for job in jobs
        ) == 1

        assert sum(
            job.channel == "sms"
            for job in jobs
        ) == 2

        assert sum(
            job.channel == "voice_call"
            for job in jobs
        ) == 2

        push_job = next(
            job for job in jobs
            if job.channel == "push_notification"
        )

        assert push_job.recipient_type == "sos_user"
        assert push_job.recipient_phone is None


def test_outbox_enqueue_does_not_dispatch_providers(
    test_client,
):
    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-no-provider@example.com",
    )

    alert = create_alert()

    with TestingSessionLocal() as db:
        jobs = enqueue_emergency_alerts(
            alerts=[alert],
            db=db,
            emergency_event_id=event_id,
        )

        dispatch_history_count = (
            db.query(EmergencyAlertDispatch)
            .filter(
                EmergencyAlertDispatch.emergency_event_id
                == event_id
            )
            .count()
        )

        assert len(jobs) == 3
        assert dispatch_history_count == 0


def test_outbox_rejects_nonexistent_event(test_client):
    _, TestingSessionLocal = test_client

    with TestingSessionLocal() as db:
        try:
            enqueue_emergency_alerts(
                alerts=[create_alert()],
                db=db,
                emergency_event_id=999999,
            )
        except ValueError as exc:
            assert "does not exist" in str(exc)
        else:
            raise AssertionError(
                "Outbox accepted a nonexistent event."
            )


def test_worker_claims_pending_job_and_increments_attempt(
    test_client,
):
    from app.services.notification_outbox_worker import (
        claim_next_job,
    )

    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-worker-claim@example.com",
    )

    with TestingSessionLocal() as db:
        enqueue_emergency_alerts(
            [create_alert()],
            db,
            event_id,
        )

        job = claim_next_job(db)

        assert job is not None
        assert job.status == "PROCESSING"
        assert job.attempt_count == 1
        assert job.lease_expires_at is not None


def test_worker_does_not_claim_an_active_job_twice(
    test_client,
):
    from app.services.notification_outbox_worker import (
        claim_next_job,
    )

    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-worker-duplicate@example.com",
    )

    with TestingSessionLocal() as db:
        enqueue_emergency_alerts(
            [create_alert()],
            db,
            event_id,
        )

        first = claim_next_job(db)
        second = claim_next_job(db)

        assert first is not None
        assert second is not None

        assert first.id != second.id


def test_worker_lease_can_be_extended(test_client):
    from app.services.notification_outbox_worker import (
        claim_next_job,
        extend_job_lease,
    )

    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-worker-lease@example.com",
    )

    with TestingSessionLocal() as db:
        enqueue_emergency_alerts(
            [create_alert()],
            db,
            event_id,
        )

        job = claim_next_job(db)
        assert job is not None

        assert extend_job_lease(
            db,
            job.id,
            lease_seconds=300,
            lease_token=job.lease_token,
        ) is True

        db.refresh(job)

        assert job.lease_expires_at is not None
        assert job.status == "PROCESSING"


def test_worker_recovers_expired_lease(test_client):
    from datetime import timedelta

    from app.services.notification_outbox_worker import (
        claim_next_job,
        utc_now,
    )

    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-worker-recovery@example.com",
    )

    with TestingSessionLocal() as db:
        enqueue_emergency_alerts(
            [create_alert()],
            db,
            event_id,
        )

        first = claim_next_job(db)
        assert first is not None

        first.lease_expires_at = (
            utc_now() - timedelta(seconds=10)
        )
        db.commit()

        recovered = claim_next_job(db)

        assert recovered is not None
        assert recovered.id == first.id
        assert recovered.status == "PROCESSING"
        assert recovered.attempt_count == 2


def test_worker_schedules_retry_with_backoff(test_client):
    from datetime import timedelta

    from app.services.notification_outbox_worker import (
        claim_next_job,
        schedule_job_retry,
        utc_now,
    )

    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-worker-retry@example.com",
    )

    with TestingSessionLocal() as db:
        enqueue_emergency_alerts(
            [create_alert()],
            db,
            event_id,
        )

        job = claim_next_job(db)
        assert job is not None

        assert schedule_job_retry(
            db,
            job.id,
            "Temporary provider failure",
            base_delay_seconds=60,
            lease_token=job.lease_token,
        ) is True

        db.refresh(job)

        assert job.status == "RETRY"
        assert job.lease_expires_at is None
        assert job.next_attempt_at is not None
        assert job.last_error == "Temporary provider failure"
        assert job.next_attempt_at >= (
            utc_now() + timedelta(seconds=59)
        )

        # It is not eligible before its retry time.
        assert claim_next_job(db) is not None


def test_worker_marks_job_sent_and_delivered(test_client):
    from app.services.notification_outbox_worker import (
        claim_next_job,
        mark_job_delivered,
        mark_job_sent,
    )

    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-worker-delivery@example.com",
    )

    with TestingSessionLocal() as db:
        enqueue_emergency_alerts(
            [create_alert()],
            db,
            event_id,
        )

        job = claim_next_job(db)
        assert job is not None

        assert mark_job_sent(
            db,
            job.id,
            provider="test_provider",
            provider_message_id="test-message-001",
            lease_token=job.lease_token,
        ) is True

        db.refresh(job)

        assert job.status == "SENT"
        assert job.provider == "test_provider"
        assert job.provider_message_id == "test-message-001"
        assert job.lease_expires_at is None

        assert mark_job_delivered(
            db,
            job.id,
            provider_message_id="test-message-001",
        ) is True

        db.refresh(job)

        assert job.status == "DELIVERED"


def test_worker_exhausted_attempts_become_failed(test_client):
    from datetime import timedelta

    from app.services.notification_outbox_worker import (
        claim_next_job,
        schedule_job_retry,
        utc_now,
    )

    TestingSessionLocal, event_id = prepare_outbox(
        test_client,
        "outbox-worker-exhausted@example.com",
    )

    with TestingSessionLocal() as db:
        enqueue_emergency_alerts(
            [create_alert()],
            db,
            event_id,
        )

        job = claim_next_job(db)
        assert job is not None

        job.max_attempts = 1
        db.commit()

        assert schedule_job_retry(
            db,
            job.id,
            "Final provider failure",
            lease_token=job.lease_token,
        ) is True

        db.refresh(job)

        assert job.status == "FAILED"
        assert job.next_attempt_at is None
        assert job.lease_expires_at is None
        assert job.last_error == "Final provider failure"


def test_concurrent_workers_only_acquire_distinct_jobs(
    tmp_path,
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.database import Base
    from app.models.emergency_event import EmergencyEventRecord
    from app.models.notification_outbox import NotificationOutbox
    from app.services.notification_outbox_worker import (
        claim_next_job,
    )

    database_path = tmp_path / "outbox-workers.db"

    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={
            "check_same_thread": False,
            "timeout": 15,
        },
    )

    Base.metadata.create_all(bind=engine)

    WorkerSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    try:
        with WorkerSessionLocal() as db:
            event = EmergencyEventRecord(
                user_id=None,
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

            db.add_all([
                NotificationOutbox(
                    emergency_event_id=event_id,
                    idempotency_key=f"worker-test-{index:064d}",
                    recipient_type="emergency_contact",
                    recipient_key=f"{index:064d}",
                    recipient_name=f"Contact {index}",
                    recipient_phone=f"+9198765432{index:02d}",
                    relationship="Family",
                    channel="sms",
                    priority="urgent",
                    message="Concurrent worker test.",
                    status="PENDING",
                    attempt_count=0,
                    max_attempts=5,
                )
                for index in range(2)
            ])

            db.commit()

        barrier = Barrier(2)

        def worker():
            with WorkerSessionLocal() as db:
                barrier.wait(timeout=10)
                job = claim_next_job(db)
                return job.id if job is not None else None

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(worker),
                executor.submit(worker),
            ]

            claimed_ids = [
                future.result(timeout=20)
                for future in futures
            ]

        assert all(job_id is not None for job_id in claimed_ids)
        assert len(set(claimed_ids)) == 2

        with WorkerSessionLocal() as db:
            processing_count = (
                db.query(NotificationOutbox)
                .filter(
                    NotificationOutbox.status == "PROCESSING"
                )
                .count()
            )

            assert processing_count == 2

    finally:
        engine.dispose()
