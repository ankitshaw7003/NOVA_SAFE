import sqlite3
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "nova_safe.db"


def create_backup() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    backup_path = DATABASE_PATH.with_name(
        f"nova_safe.db.backup-before-push-ledger-{timestamp}"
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

        required_tables = {
            "notification_outbox",
            "user_devices",
        }

        missing_tables = required_tables - existing_tables

        if missing_tables:
            raise RuntimeError(
                f"Required tables are missing: {sorted(missing_tables)}"
            )

        if "push_delivery_ledger" in existing_tables:
            print("push_delivery_ledger table already exists.")
            print("Migration skipped; no schema changes were made.")
            return

        backup_path = create_backup()
        print("Database backup created:", backup_path)

        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            CREATE TABLE push_delivery_ledger (
                id INTEGER PRIMARY KEY,

                outbox_job_id INTEGER NOT NULL,
                user_device_id INTEGER NOT NULL,

                status VARCHAR(20) NOT NULL DEFAULT 'PENDING',

                provider_message_id VARCHAR(255) NULL,

                accepted_at DATETIME NULL,

                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

                CONSTRAINT uq_push_delivery_job_device
                    UNIQUE (outbox_job_id, user_device_id),

                CONSTRAINT ck_push_delivery_ledger_status
                    CHECK (
                        status IN ('PENDING', 'ACCEPTED', 'FAILED')
                    ),

                FOREIGN KEY (outbox_job_id)
                    REFERENCES notification_outbox(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (user_device_id)
                    REFERENCES user_devices(id)
                    ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_push_delivery_ledger_job_status
            ON push_delivery_ledger(outbox_job_id, status)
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

        print("Push delivery ledger migration: PASSED")
        print("Foreign key check: PASSED")
        print("Database integrity: PASSED")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
