from datetime import timedelta

from app.models import User
from app.models.emergency_dispatch_claim import EmergencyDispatchClaim
from app.models.emergency_event import EmergencyEventRecord
from app.services.dispatch_claim_service import (
    claim_dispatch,
    complete_dispatch_claim,
    create_recipient_key,
    fail_dispatch_claim,
    utc_now,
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


def prepare_event(test_client, email):
    client, TestingSessionLocal = test_client

    create_user(
        client,
        "Claim Test User",
        email,
    )

    event_id = create_event(
        TestingSessionLocal,
        email,
    )

    recipient_key = create_recipient_key(
        recipient_type="emergency_contact",
        recipient_phone="+919876543210",
        recipient_name="Emergency Contact",
    )

    return TestingSessionLocal, event_id, recipient_key


def test_first_dispatch_claim_is_created(test_client):
    TestingSessionLocal, event_id, recipient_key = prepare_event(
        test_client,
        "claim-first@example.com",
    )

    with TestingSessionLocal() as db:
        claim = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert claim is not None
        assert claim.attempt_number == 1
        assert claim.status == "IN_PROGRESS"
        assert claim.lease_expires_at is not None


def test_duplicate_active_claim_is_rejected(test_client):
    TestingSessionLocal, event_id, recipient_key = prepare_event(
        test_client,
        "claim-duplicate@example.com",
    )

    with TestingSessionLocal() as db:
        first = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        second = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert first is not None
        assert second is None

        records = (
            db.query(EmergencyDispatchClaim)
            .filter(
                EmergencyDispatchClaim.emergency_event_id
                == event_id
            )
            .all()
        )

        assert len(records) == 1


def test_completed_claim_rejects_duplicate(test_client):
    TestingSessionLocal, event_id, recipient_key = prepare_event(
        test_client,
        "claim-completed@example.com",
    )

    with TestingSessionLocal() as db:
        first = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert first is not None

        assert complete_dispatch_claim(
            db,
            first.id,
        ) is True

        second = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert second is None


def test_failed_claim_can_be_retried(test_client):
    TestingSessionLocal, event_id, recipient_key = prepare_event(
        test_client,
        "claim-retry@example.com",
    )

    with TestingSessionLocal() as db:
        first = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert first is not None
        assert first.attempt_number == 1

        assert fail_dispatch_claim(
            db,
            first.id,
            "Test provider failure",
        ) is True

        second = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert second is not None
        assert second.id == first.id
        assert second.attempt_number == 2
        assert second.status == "IN_PROGRESS"
        assert second.last_error is None


def test_expired_claim_can_be_recovered(test_client):
    TestingSessionLocal, event_id, recipient_key = prepare_event(
        test_client,
        "claim-expired@example.com",
    )

    with TestingSessionLocal() as db:
        first = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert first is not None

        first.lease_expires_at = (
            utc_now() - timedelta(seconds=10)
        )

        db.commit()

        recovered = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        assert recovered is not None
        assert recovered.id == first.id
        assert recovered.attempt_number == 2
        assert recovered.status == "IN_PROGRESS"


def test_different_channels_have_independent_claims(test_client):
    TestingSessionLocal, event_id, recipient_key = prepare_event(
        test_client,
        "claim-channels@example.com",
    )

    with TestingSessionLocal() as db:
        sms_claim = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        voice_claim = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="voice_call",
        )

        assert sms_claim is not None
        assert voice_claim is not None
        assert sms_claim.id != voice_claim.id
        assert sms_claim.attempt_number == 1
        assert voice_claim.attempt_number == 1


def test_different_recipients_have_independent_claims(test_client):
    TestingSessionLocal, event_id, recipient_key = prepare_event(
        test_client,
        "claim-recipients@example.com",
    )

    second_recipient_key = create_recipient_key(
        recipient_type="emergency_contact",
        recipient_phone="+919876543211",
        recipient_name="Second Emergency Contact",
    )

    with TestingSessionLocal() as db:
        first = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=recipient_key,
            channel="sms",
        )

        second = claim_dispatch(
            db=db,
            emergency_event_id=event_id,
            recipient_key=second_recipient_key,
            channel="sms",
        )

        assert first is not None
        assert second is not None
        assert first.id != second.id


def test_claim_rejects_invalid_recipient_key(test_client):
    TestingSessionLocal, event_id, _ = prepare_event(
        test_client,
        "claim-invalid-key@example.com",
    )

    with TestingSessionLocal() as db:
        try:
            claim_dispatch(
                db=db,
                emergency_event_id=event_id,
                recipient_key="invalid",
                channel="sms",
            )
        except ValueError as exc:
            assert "64-character" in str(exc)
        else:
            raise AssertionError(
                "Invalid recipient key was accepted."
            )


def test_concurrent_sessions_only_one_claim_is_acquired(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.database import Base
    from app.models import User

    database_path = tmp_path / "concurrent-claims.db"

    test_engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={
            "check_same_thread": False,
            "timeout": 15,
        },
    )

    Base.metadata.create_all(bind=test_engine)

    ConcurrentSessionLocal = sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    try:
        with ConcurrentSessionLocal() as db:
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

        recipient_key = create_recipient_key(
            recipient_type="emergency_contact",
            recipient_phone="+919876543210",
            recipient_name="Concurrent Contact",
        )

        barrier = Barrier(2)

        def competing_worker():
            with ConcurrentSessionLocal() as db:
                barrier.wait(timeout=10)

                return claim_dispatch(
                    db=db,
                    emergency_event_id=event_id,
                    recipient_key=recipient_key,
                    channel="sms",
                )

        with ThreadPoolExecutor(max_workers=2) as executor:
            first_future = executor.submit(competing_worker)
            second_future = executor.submit(competing_worker)

            results = [
                first_future.result(timeout=20),
                second_future.result(timeout=20),
            ]

        acquired = [
            result
            for result in results
            if result is not None
        ]

        rejected = [
            result
            for result in results
            if result is None
        ]

        assert len(acquired) == 1
        assert len(rejected) == 1
        assert acquired[0].attempt_number == 1
        assert acquired[0].status == "IN_PROGRESS"

        with ConcurrentSessionLocal() as db:
            claims = (
                db.query(EmergencyDispatchClaim)
                .filter(
                    EmergencyDispatchClaim.emergency_event_id
                    == event_id
                )
                .all()
            )

            assert len(claims) == 1

    finally:
        test_engine.dispose()
