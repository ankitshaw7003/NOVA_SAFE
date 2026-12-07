import sqlite3
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "nova_safe.db"


def create_backup() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    backup_path = DATABASE_PATH.with_name(
        f"nova_safe.db.backup-before-lease-token-{timestamp}"
    )

    source = sqlite3.connect(DATABASE_PATH)
    destination = sqlite3.connect(backup_path)

    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    return backup_path


def migrate() -> None:
    if not DATABASE_PATH.is_file():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_PATH}"
        )

    connection = sqlite3.connect(DATABASE_PATH)

    try:
        connection.execute("PRAGMA foreign_keys=ON")

        existing_tables = {
            row[0]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }

        if "notification_outbox" not in existing_tables:
            raise RuntimeError(
                "notification_outbox table does not exist."
            )

        existing_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(notification_outbox)"
            ).fetchall()
        }

        if "lease_token" in existing_columns:
            print("lease_token column already exists.")
            return

        backup_path = create_backup()
        print("Database backup created:", backup_path)

        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            ALTER TABLE notification_outbox
            ADD COLUMN lease_token VARCHAR(64) NULL
            """
        )

        foreign_key_violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if foreign_key_violations:
            raise RuntimeError(
                "Foreign key check failed: "
                f"{foreign_key_violations}"
            )

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(
                f"Database integrity check failed: {integrity}"
            )

        connection.commit()

        print("Lease token migration: PASSED")
        print("Foreign key check: PASSED")
        print("Database integrity: PASSED")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
