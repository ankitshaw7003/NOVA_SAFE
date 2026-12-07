import argparse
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
            "Configured database file does not exist: "
            f"{database_path}"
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
    """

    if max_jobs <= 0:
        raise ValueError("max_jobs must be positive.")

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive.")

    counts: dict[str, int] = {}
    processed = 0

    print()
    print("NOVA SAFE Notification Outbox Worker")
    print("------------------------------------")
    print(f"Maximum jobs: {max_jobs}")
    print(f"Lease duration: {lease_seconds} seconds")
    print()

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
            print("Queue is empty. Stopping worker.")
            break

        processed += 1

        counts[result.status] = (
            counts.get(result.status, 0) + 1
        )

        print(
            f"[{result.status}] "
            f"Job ID: {result.job_id} | "
            f"Channel: {result.channel}"
        )

        if result.provider:
            print(f"  Provider: {result.provider}")

        if result.error:
            print(f"  Error: {result.error}")

    print()
    print("Worker Summary")
    print("--------------")
    print(f"Jobs processed: {processed}")

    if counts:
        for status, count in sorted(counts.items()):
            print(f"{status}: {count}")
    else:
        print("No jobs were processed.")

    if processed >= max_jobs:
        print("Maximum job limit reached.")

    print("Worker stopped.")
    print()

    return counts


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""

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
        print(
            "\nWorker interrupted by user.",
            file=sys.stderr,
        )
        return 130

    except Exception as exc:
        print(
            f"\nWorker error: {exc}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
