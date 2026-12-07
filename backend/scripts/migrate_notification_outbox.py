import sqlite3
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "nova_safe.db"


def create_backup() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    backup_path = DATABASE_PATH.with_name(
        f"nova_safe.db.backup-before-outbox-{timestamp}"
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

        if "notification_outbox" in existing_tables:
            print("Notification outbox table already exists.")
            return

        backup_path = create_backup()
        print("Database backup created:", backup_path)

        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            CREATE TABLE notification_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                emergency_event_id INTEGER NOT NULL,

                idempotency_key VARCHAR(64) NOT NULL UNIQUE,

                recipient_type VARCHAR(50) NOT NULL,

                recipient_key VARCHAR(64) NOT NULL,

                recipient_name VARCHAR(100) NOT NULL,

                recipient_phone VARCHAR(30) NULL,

                relationship VARCHAR(50) NULL,

                channel VARCHAR(30) NOT NULL,

                priority VARCHAR(20) NOT NULL,

                message TEXT NOT NULL,

                status VARCHAR(20) NOT NULL DEFAULT 'PENDING',

                attempt_count INTEGER NOT NULL DEFAULT 0,

                max_attempts INTEGER NOT NULL DEFAULT 5,

                next_attempt_at DATETIME NULL,

                lease_expires_at DATETIME NULL,

                provider VARCHAR(100) NULL,

                provider_message_id VARCHAR(255) NULL,

                last_error TEXT NULL,

                created_at DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                CONSTRAINT ck_notification_outbox_status
                    CHECK (
                        status IN (
                            'PENDING',
                            'PROCESSING',
                            'RETRY',
                            'SENT',
                            'DELIVERED',
                            'FAILED'
                        )
                    ),

                CONSTRAINT ck_notification_outbox_channel
                    CHECK (
                        channel IN (
                            'sms',
                            'voice_call',
                            'push_notification'
                        )
                    ),

                CONSTRAINT ck_notification_outbox_attempt_count
                    CHECK (attempt_count >= 0),

                CONSTRAINT ck_notification_outbox_max_attempts
                    CHECK (max_attempts >= 1),

                FOREIGN KEY(emergency_event_id)
                    REFERENCES emergency_events(id)
                    ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_notification_outbox_status
            ON notification_outbox(status)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_notification_outbox_next_attempt
            ON notification_outbox(next_attempt_at)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_notification_outbox_lease
            ON notification_outbox(lease_expires_at)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_notification_outbox_event
            ON notification_outbox(emergency_event_id)
            """
        )

        violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            raise RuntimeError(
                f"Foreign key violations: {violations}"
            )

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(
                f"Database integrity check failed: {integrity}"
            )

        connection.commit()

        print("Notification outbox migration: PASSED")
        print("Foreign key check: PASSED")
        print("Database integrity: PASSED")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
