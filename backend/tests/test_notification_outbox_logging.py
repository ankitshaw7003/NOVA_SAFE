import logging
from types import SimpleNamespace

from scripts import run_notification_outbox_worker as runner


class FakeSession:
    def close(self):
        pass


class FakeSessionFactory:
    def __call__(self):
        return FakeSession()


def make_result(
    job_id=101,
    channel="sms",
    status="SENT",
    error=None,
):
    return SimpleNamespace(
        job_id=job_id,
        channel=channel,
        status=status,
        provider="mock_provider",
        error=error,
    )


def test_runner_logs_start_job_and_summary(caplog):
    results = [
        make_result(job_id=101, status="SENT"),
        make_result(job_id=102, status="RETRY"),
        None,
    ]

    def processor(db, lease_seconds):
        return results.pop(0)

    with caplog.at_level(logging.INFO, logger=runner.__name__):
        counts = runner.run_worker(
            max_jobs=5,
            lease_seconds=120,
            session_factory=FakeSessionFactory(),
            processor=processor,
        )

    assert counts == {"SENT": 1, "RETRY": 1}

    messages = [record.getMessage() for record in caplog.records]

    for event in (
        "outbox_worker_started",
        "outbox_job_processed",
        "outbox_queue_empty",
        "outbox_worker_summary",
        "outbox_worker_stopped",
    ):
        assert any(event in message for message in messages)


def test_runner_never_logs_raw_provider_error(caplog):
    sensitive_error = (
        "Provider rejected +919876543210 at "
        "22.5726,88.3639: emergency details"
    )

    results = [
        make_result(job_id=103, status="RETRY", error=sensitive_error),
        None,
    ]

    def processor(db, lease_seconds):
        return results.pop(0)

    with caplog.at_level(logging.INFO, logger=runner.__name__):
        runner.run_worker(
            max_jobs=5,
            lease_seconds=120,
            session_factory=FakeSessionFactory(),
            processor=processor,
        )

    all_logs = "\n".join(
        record.getMessage() for record in caplog.records
    )

    assert "+919876543210" not in all_logs
    assert "22.5726" not in all_logs
    assert "88.3639" not in all_logs
    assert "emergency details" not in all_logs


def test_runner_logs_maximum_job_limit(caplog):
    results = [make_result(job_id=201)]

    def processor(db, lease_seconds):
        return results.pop(0) if results else None

    with caplog.at_level(logging.INFO, logger=runner.__name__):
        runner.run_worker(
            max_jobs=1,
            lease_seconds=120,
            session_factory=FakeSessionFactory(),
            processor=processor,
        )

    messages = [record.getMessage() for record in caplog.records]

    assert any(
        "outbox_worker_max_jobs_reached" in message
        for message in messages
    )


def test_runner_logs_failure_without_exception_message(
    caplog,
    monkeypatch,
):
    sensitive_message = (
        "Database failed for +919876543210 at 22.5726,88.3639"
    )

    monkeypatch.setattr(runner, "validate_database", lambda: None)

    def fail_worker(**kwargs):
        raise RuntimeError(sensitive_message)

    monkeypatch.setattr(runner, "run_worker", fail_worker)

    with caplog.at_level(logging.ERROR, logger=runner.__name__):
        exit_code = runner.main([])

    assert exit_code == 1

    all_logs = "\n".join(
        record.getMessage() for record in caplog.records
    )

    assert "outbox_worker_failed" in all_logs
    assert "RuntimeError" in all_logs
    assert "+919876543210" not in all_logs
    assert "22.5726" not in all_logs
    assert "88.3639" not in all_logs
