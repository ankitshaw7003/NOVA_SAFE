from types import SimpleNamespace

import pytest

from scripts.run_notification_outbox_worker import (
    positive_integer,
    run_worker,
)


class FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeSessionFactory:
    def __init__(self):
        self.sessions = []

    def __call__(self):
        session = FakeSession()
        self.sessions.append(session)
        return session


def make_result(
    job_id,
    channel="sms",
    status="SENT",
):
    return SimpleNamespace(
        job_id=job_id,
        channel=channel,
        status=status,
        provider="mock_test_provider",
        error=None,
    )


def test_runner_stops_when_queue_is_empty():
    factory = FakeSessionFactory()

    def processor(db, lease_seconds):
        return None

    counts = run_worker(
        max_jobs=10,
        lease_seconds=120,
        session_factory=factory,
        processor=processor,
    )

    assert counts == {}
    assert len(factory.sessions) == 1
    assert factory.sessions[0].closed is True


def test_runner_processes_jobs_up_to_maximum():
    factory = FakeSessionFactory()
    results = [
        make_result(1, "sms"),
        make_result(2, "voice_call"),
        make_result(3, "push_notification"),
    ]

    processed_ids = []

    def processor(db, lease_seconds):
        assert lease_seconds == 90

        if not results:
            return None

        result = results.pop(0)
        processed_ids.append(result.job_id)

        return result

    counts = run_worker(
        max_jobs=2,
        lease_seconds=90,
        session_factory=factory,
        processor=processor,
    )

    assert processed_ids == [1, 2]
    assert counts == {"SENT": 2}

    assert len(factory.sessions) == 2
    assert all(
        session.closed
        for session in factory.sessions
    )


def test_runner_counts_different_job_statuses():
    factory = FakeSessionFactory()

    results = [
        make_result(1, status="SENT"),
        make_result(2, status="RETRY"),
        make_result(3, status="FAILED"),
    ]

    def processor(db, lease_seconds):
        if not results:
            return None

        return results.pop(0)

    counts = run_worker(
        max_jobs=5,
        lease_seconds=120,
        session_factory=factory,
        processor=processor,
    )

    assert counts == {
        "SENT": 1,
        "RETRY": 1,
        "FAILED": 1,
    }

    assert len(factory.sessions) == 4
    assert all(
        session.closed
        for session in factory.sessions
    )


def test_runner_closes_session_when_processor_raises():
    factory = FakeSessionFactory()

    def failing_processor(db, lease_seconds):
        raise RuntimeError("Simulated worker error")

    with pytest.raises(
        RuntimeError,
        match="Simulated worker error",
    ):
        run_worker(
            max_jobs=5,
            lease_seconds=120,
            session_factory=factory,
            processor=failing_processor,
        )

    assert len(factory.sessions) == 1
    assert factory.sessions[0].closed is True


@pytest.mark.parametrize(
    "value",
    ["0", "-1", "abc", "1.5"],
)
def test_positive_integer_rejects_invalid_values(value):
    with pytest.raises(Exception):
        positive_integer(value)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("1", 1),
        ("10", 10),
        ("120", 120),
    ],
)
def test_positive_integer_accepts_valid_values(
    value,
    expected,
):
    assert positive_integer(value) == expected
