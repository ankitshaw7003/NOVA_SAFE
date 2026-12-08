import argparse
import logging
import sys

from pathlib import Path
from typing import Callable

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.db.database import SessionLocal, engine
from app.services.notification_outbox_dispatcher import (
    OutboxProcessResult,
    process_next_job,
)


logger = logging.getLogger(__name__)


def positive_integer(value: str) -> int:
    """Validate a positive integer supplied through CLI arguments."""

    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "Value must be an integer."
        ) from exc

    if number <= 0:
        raise argparse.ArgumentTypeError(
            "Value must be greater than zero."
        )

    return number


def build_parser() -> argparse.ArgumentParser:
    """Create command-line argument parser."""

    parser = argparse.ArgumentParser(
        description=(
            "Run the NOVA SAFE notification outbox worker."
        )
    )

    parser.add_argument(
        "--max-jobs",
        type=positive_integer,
        default=10,
        help=(
            "Maximum number of jobs to process in one run. "
            "Default: 10."
        ),
    )

    parser.add_argument(
        "--lease-seconds",
        type=positive_integer,
        default=120,
        help=(
            "Worker lease duration in seconds. "
            "Default: 120."
        ),
    )

    return parser


def validate_database() -> None:
    """
    Validate the configured SQLite database before processing.

    This prevents accidentally creating a new empty database
    when the runner is launched from the wrong directory.
    """

    if engine.dialect.name != "sqlite":
        raise RuntimeError(
            "The current notification worker requires SQLite."
        )

    database_name = engine.url.database

    if not database_name:
        raise RuntimeError(
            "The configured database path is missing."
        )

    database_path = Path(database_name)

    if not database_path.is_absolute():
        database_path = Path.cwd() / database_path

    if not database_path.is_file():
        raise RuntimeError(
            "Configured database file does not exist."
        )

    database_inspector = inspect(engine)

    required_tables = {
        "emergency_events",
        "notification_outbox",
    }

    existing_tables = set(
        database_inspector.get_table_names()
    )

    missing_tables = required_tables - existing_tables

    if missing_tables:
        raise RuntimeError(
            "Required database tables are missing: "
            + ", ".join(sorted(missing_tables))
        )


def run_worker(
    max_jobs: int,
    lease_seconds: int,
    session_factory: Callable[[], Session] = SessionLocal,
    processor: Callable[..., OutboxProcessResult | None] = process_next_job,
) -> dict[str, int]:
    """
    Process up to max_jobs notification jobs.

    A new database session is created and closed for every job.
    Processing stops when the queue has no eligible job.

    Logs contain operational metadata only. Raw provider errors,
    recipient information, emergency messages, and locations
    are deliberately excluded.
    """

    if max_jobs <= 0:
        raise ValueError("max_jobs must be positive.")

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive.")

    counts: dict[str, int] = {}
    processed = 0

    logger.info(
        "outbox_worker_started max_jobs=%d lease_seconds=%d",
        max_jobs,
        lease_seconds,
    )

    while processed < max_jobs:
        db = session_factory()

        try:
            result = processor(
                db=db,
                lease_seconds=lease_seconds,
            )
        finally:
            db.close()

        if result is None:
            logger.info("outbox_queue_empty")
            break

        processed += 1

        counts[result.status] = (
            counts.get(result.status, 0) + 1
        )

        logger.info(
            "outbox_job_processed job_id=%s channel=%s status=%s",
            result.job_id,
            result.channel,
            result.status,
        )

    logger.info(
        "outbox_worker_summary processed=%d status_counts=%s",
        processed,
        ",".join(
            f"{status}:{count}"
            for status, count in sorted(counts.items())
        ) or "none",
    )

    if processed >= max_jobs:
        logger.info(
            "outbox_worker_max_jobs_reached max_jobs=%d",
            max_jobs,
        )

    logger.info("outbox_worker_stopped")

    return counts


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s %(message)s"
        ),
        stream=sys.stderr,
    )

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        validate_database()

        run_worker(
            max_jobs=args.max_jobs,
            lease_seconds=args.lease_seconds,
        )

        return 0

    except KeyboardInterrupt:
        logger.warning("outbox_worker_interrupted")
        return 130

    except Exception as exc:
        logger.error(
            "outbox_worker_failed exception_type=%s",
            type(exc).__name__,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
