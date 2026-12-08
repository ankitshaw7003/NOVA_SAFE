from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from app.services import notification_outbox_dispatcher as dispatcher


def database_error(message="Simulated database failure"):
    return OperationalError(
        "UPDATE notification_outbox",
        {},
        Exception(message),
    )


class FakeSession:
    def __init__(self):
        self.rollback_count = 0

    def rollback(self):
        self.rollback_count += 1


def claimed_job(channel="sms"):
    return SimpleNamespace(
        id=101,
        channel=channel,
        lease_token="a" * 64,
    )


def test_claim_database_failure_propagates(
    monkeypatch,
):
    db = FakeSession()
    expected_error = database_error("Claim failed")

    def fail_claim(**kwargs):
        raise expected_error

    monkeypatch.setattr(
        dispatcher,
        "claim_next_job",
        fail_claim,
    )

    with pytest.raises(OperationalError):
        dispatcher.process_next_job(db)

    assert db.rollback_count == 0


def test_mark_sent_database_failure_does_not_schedule_retry(
    monkeypatch,
):
    db = FakeSession()
    job = claimed_job()
    scheduled_retries = []

    provider_result = SimpleNamespace(
        status="accepted",
        provider="mock_sms_provider",
        message="Accepted",
        provider_message_id="message-123",
    )

    monkeypatch.setattr(
        dispatcher,
        "claim_next_job",
        lambda **kwargs: job,
    )

    monkeypatch.setattr(
        dispatcher,
        "_call_provider",
        lambda claimed: provider_result,
    )

    def fail_mark_sent(**kwargs):
        raise database_error("Could not persist SENT status")

    def record_retry(**kwargs):
        scheduled_retries.append(kwargs)
        return True

    monkeypatch.setattr(
        dispatcher,
        "mark_job_sent",
        fail_mark_sent,
    )

    monkeypatch.setattr(
        dispatcher,
        "schedule_job_retry",
        record_retry,
    )

    with pytest.raises(OperationalError):
        dispatcher.process_next_job(db)

    assert scheduled_retries == []
    assert db.rollback_count == 1


def test_retry_database_failure_propagates(
    monkeypatch,
):
    db = FakeSession()
    job = claimed_job()

    monkeypatch.setattr(
        dispatcher,
        "claim_next_job",
        lambda **kwargs: job,
    )

    def failing_provider(claimed):
        raise RuntimeError("Simulated provider outage")

    monkeypatch.setattr(
        dispatcher,
        "_call_provider",
        failing_provider,
    )

    def fail_retry(**kwargs):
        raise database_error("Could not persist retry")

    monkeypatch.setattr(
        dispatcher,
        "schedule_job_retry",
        fail_retry,
    )

    with pytest.raises(OperationalError):
        dispatcher.process_next_job(db)

    assert db.rollback_count == 1


def test_failed_job_persistence_error_propagates(
    monkeypatch,
):
    db = FakeSession()
    job = claimed_job()

    monkeypatch.setattr(
        dispatcher,
        "claim_next_job",
        lambda **kwargs: job,
    )

    def invalid_provider_request(claimed):
        raise ValueError("Invalid notification payload")

    monkeypatch.setattr(
        dispatcher,
        "_call_provider",
        invalid_provider_request,
    )

    def fail_mark_failed(**kwargs):
        raise database_error("Could not persist FAILED status")

    monkeypatch.setattr(
        dispatcher,
        "mark_job_failed",
        fail_mark_failed,
    )

    with pytest.raises(OperationalError):
        dispatcher.process_next_job(db)

    assert db.rollback_count == 1
