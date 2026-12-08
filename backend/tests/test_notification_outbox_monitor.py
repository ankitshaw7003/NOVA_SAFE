from datetime import datetime, timedelta

from app.models.emergency_event import EmergencyEventRecord
from app.models.notification_outbox import NotificationOutbox


def create_monitor_event(db, now):
    event = EmergencyEventRecord(
        user_id=None,
        emergency_type="accident",
        confidence=0.95,
        severity=0.90,
        risk_level="Critical",
        risk_score=90.0,
        confirmed=True,
        emergency_action_required=True,
        latitude=None,
        longitude=None,
        status="ACTIVE",
        created_at=now,
    )

    db.add(event)
    db.commit()
    db.refresh(event)

    return event.id


def create_monitor_job(
    db,
    event_id,
    suffix,
    now,
    status="PENDING",
    created_at=None,
    next_attempt_at=None,
    lease_expires_at=None,
):
    job = NotificationOutbox(
        emergency_event_id=event_id,
        idempotency_key=f"monitor-test-{suffix}",
        recipient_type="emergency_contact",
        recipient_key=f"recipient-{suffix}",
        recipient_name="Monitoring Test Contact",
        recipient_phone=None,
        relationship=None,
        channel="sms",
        priority="urgent",
        message="Monitoring test notification.",
        status=status,
        attempt_count=1 if status != "PENDING" else 0,
        max_attempts=5,
        next_attempt_at=next_attempt_at,
        lease_expires_at=lease_expires_at,
        lease_token=(
            "a" * 64 if status == "PROCESSING" else None
        ),
        created_at=created_at or now,
        updated_at=now,
    )

    db.add(job)
    return job


def test_empty_outbox_returns_zero_counts(test_client):
    from app.services.notification_outbox_monitor import (
        get_notification_outbox_stats,
    )

    _, TestingSessionLocal = test_client
    now = datetime(2026, 12, 8, 12, 0, 0)

    with TestingSessionLocal() as db:
        stats = get_notification_outbox_stats(
            db=db,
            now=now,
        )

    assert stats == {
        "pending_count": 0,
        "due_retry_count": 0,
        "processing_count": 0,
        "expired_lease_count": 0,
        "sent_count": 0,
        "delivered_count": 0,
        "failed_count": 0,
        "oldest_pending_age_seconds": None,
    }


def test_monitor_counts_all_statuses_and_retry_eligibility(
    test_client,
):
    from app.services.notification_outbox_monitor import (
        get_notification_outbox_stats,
    )

    _, TestingSessionLocal = test_client
    now = datetime(2026, 12, 8, 12, 0, 0)

    with TestingSessionLocal() as db:
        event_id = create_monitor_event(db, now)

        create_monitor_job(
            db,
            event_id,
            "pending-old",
            now,
            status="PENDING",
            created_at=now - timedelta(minutes=10),
        )

        create_monitor_job(
            db,
            event_id,
            "pending-new",
            now,
            status="PENDING",
            created_at=now - timedelta(minutes=2),
        )

        create_monitor_job(
            db,
            event_id,
            "retry-due",
            now,
            status="RETRY",
            next_attempt_at=now - timedelta(seconds=30),
        )

        create_monitor_job(
            db,
            event_id,
            "retry-no-time",
            now,
            status="RETRY",
            next_attempt_at=None,
        )

        create_monitor_job(
            db,
            event_id,
            "retry-future",
            now,
            status="RETRY",
            next_attempt_at=now + timedelta(minutes=5),
        )

        create_monitor_job(
            db,
            event_id,
            "processing-active",
            now,
            status="PROCESSING",
            lease_expires_at=now + timedelta(minutes=2),
        )

        create_monitor_job(
            db,
            event_id,
            "processing-expired",
            now,
            status="PROCESSING",
            lease_expires_at=now - timedelta(seconds=1),
        )

        create_monitor_job(
            db,
            event_id,
            "sent",
            now,
            status="SENT",
        )

        create_monitor_job(
            db,
            event_id,
            "delivered",
            now,
            status="DELIVERED",
        )

        create_monitor_job(
            db,
            event_id,
            "failed",
            now,
            status="FAILED",
        )

        db.commit()

        stats = get_notification_outbox_stats(
            db=db,
            now=now,
        )

    assert stats["pending_count"] == 2
    assert stats["due_retry_count"] == 2
    assert stats["processing_count"] == 2
    assert stats["expired_lease_count"] == 1
    assert stats["sent_count"] == 1
    assert stats["delivered_count"] == 1
    assert stats["failed_count"] == 1
    assert stats["oldest_pending_age_seconds"] == 600


def test_monitor_calculates_oldest_pending_age_only(
    test_client,
):
    from app.services.notification_outbox_monitor import (
        get_notification_outbox_stats,
    )

    _, TestingSessionLocal = test_client
    now = datetime(2026, 12, 8, 12, 0, 0)

    with TestingSessionLocal() as db:
        event_id = create_monitor_event(db, now)

        create_monitor_job(
            db,
            event_id,
            "old-pending",
            now,
            status="PENDING",
            created_at=now - timedelta(minutes=7, seconds=15),
        )

        create_monitor_job(
            db,
            event_id,
            "new-pending",
            now,
            status="PENDING",
            created_at=now - timedelta(seconds=20),
        )

        create_monitor_job(
            db,
            event_id,
            "old-retry",
            now,
            status="RETRY",
            created_at=now - timedelta(days=2),
            next_attempt_at=now + timedelta(minutes=10),
        )

        db.commit()

        stats = get_notification_outbox_stats(
            db=db,
            now=now,
        )

    assert stats["pending_count"] == 2
    assert stats["due_retry_count"] == 0
    assert stats["oldest_pending_age_seconds"] == 435


def test_monitor_does_not_modify_outbox_jobs(test_client):
    from app.services.notification_outbox_monitor import (
        get_notification_outbox_stats,
    )

    _, TestingSessionLocal = test_client
    now = datetime(2026, 12, 8, 12, 0, 0)

    with TestingSessionLocal() as db:
        event_id = create_monitor_event(db, now)

        pending = create_monitor_job(
            db,
            event_id,
            "readonly-pending",
            now,
            status="PENDING",
        )

        processing = create_monitor_job(
            db,
            event_id,
            "readonly-processing",
            now,
            status="PROCESSING",
            lease_expires_at=now - timedelta(seconds=10),
        )

        retry = create_monitor_job(
            db,
            event_id,
            "readonly-retry",
            now,
            status="RETRY",
            next_attempt_at=now - timedelta(seconds=10),
        )

        db.commit()

        original = {
            pending.id: pending.status,
            processing.id: processing.status,
            retry.id: retry.status,
        }

        get_notification_outbox_stats(
            db=db,
            now=now,
        )

        db.expire_all()

        current = {
            job.id: job.status
            for job in db.query(NotificationOutbox).all()
        }

    assert current == original
