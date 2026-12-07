import sqlite3
from datetime import datetime
from pathlib import Path


DATABASE_PATH = Path("nova_safe.db")


def create_backup() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    backup_path = DATABASE_PATH.with_name(
        f"nova_safe.db.backup-before-dispatch-migration-{timestamp}"
    )

    source = sqlite3.connect(DATABASE_PATH)
    destination = sqlite3.connect(backup_path)

    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    return backup_path


def migrate():
    if not DATABASE_PATH.exists():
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

        if "emergency_events" not in existing_tables:
            raise RuntimeError(
                "emergency_events table does not exist."
            )

        if "emergency_alert_dispatches" in existing_tables:
            print(
                "Dispatch table already exists. "
                "No migration performed."
            )
            return

        orphaned_events = connection.execute(
            """
            SELECT COUNT(*)
            FROM emergency_events
            WHERE id IS NULL
            """
        ).fetchone()[0]

        if orphaned_events:
            raise RuntimeError(
                "Invalid emergency event records found."
            )

        backup_path = create_backup()

        print("Database backup created:", backup_path)

        original_event_count = connection.execute(
            "SELECT COUNT(*) FROM emergency_events"
        ).fetchone()[0]

        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            CREATE TABLE emergency_alert_dispatches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                emergency_event_id INTEGER NOT NULL,
                recipient_type VARCHAR(50) NOT NULL,
                recipient_name VARCHAR(100) NOT NULL,
                recipient_phone VARCHAR(20) NULL,
                relationship VARCHAR(50) NULL,
                channel VARCHAR(30) NOT NULL,
                priority VARCHAR(20) NOT NULL,
                provider VARCHAR(100) NOT NULL,
                status VARCHAR(30) NOT NULL,
                provider_message TEXT NULL,
                attempt_number INTEGER NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(emergency_event_id)
                    REFERENCES emergency_events(id)
                    ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_emergency_alert_dispatches_id
            ON emergency_alert_dispatches(id)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_emergency_alert_dispatches_event_id
            ON emergency_alert_dispatches(emergency_event_id)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_emergency_alert_dispatches_status
            ON emergency_alert_dispatches(status)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_emergency_alert_dispatches_created_at
            ON emergency_alert_dispatches(created_at)
            """
        )

        foreign_key_check = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if foreign_key_check:
            raise RuntimeError(
                f"Foreign key check failed: {foreign_key_check}"
            )

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(
                f"Database integrity check failed: {integrity}"
            )

        migrated_event_count = connection.execute(
            "SELECT COUNT(*) FROM emergency_events"
        ).fetchone()[0]

        if migrated_event_count != original_event_count:
            raise RuntimeError(
                "Emergency event record count changed."
            )

        connection.commit()

        print("Emergency alert dispatch migration: PASSED")
        print("Emergency event records before:", original_event_count)
        print("Emergency event records after:", migrated_event_count)
        print("Foreign key check: PASSED")
        print("Database integrity: PASSED")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
