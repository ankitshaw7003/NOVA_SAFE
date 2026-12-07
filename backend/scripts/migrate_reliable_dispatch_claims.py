import sqlite3
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "nova_safe.db"


def create_backup() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    backup_path = DATABASE_PATH.with_name(
        f"nova_safe.db.backup-before-reliable-claims-{timestamp}"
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

        if "emergency_dispatch_claims" in existing_tables:
            print(
                "Reliable dispatch claims table already exists."
            )
            return

        backup_path = create_backup()
        print("Database backup created:", backup_path)

        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            CREATE TABLE emergency_dispatch_claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                emergency_event_id INTEGER NOT NULL,

                recipient_key VARCHAR(64) NOT NULL,

                channel VARCHAR(30) NOT NULL,

                status VARCHAR(20) NOT NULL
                    DEFAULT 'IN_PROGRESS',

                attempt_number INTEGER NOT NULL DEFAULT 1,

                lease_expires_at DATETIME NULL,

                last_error TEXT NULL,

                created_at DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                CONSTRAINT uq_emergency_dispatch_claim_identity
                    UNIQUE (
                        emergency_event_id,
                        recipient_key,
                        channel
                    ),

                CONSTRAINT ck_emergency_dispatch_claim_status
                    CHECK (
                        status IN (
                            'IN_PROGRESS',
                            'COMPLETED',
                            'FAILED'
                        )
                    ),

                CONSTRAINT ck_emergency_dispatch_claim_attempt
                    CHECK (attempt_number >= 1),

                FOREIGN KEY(emergency_event_id)
                    REFERENCES emergency_events(id)
                    ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_emergency_dispatch_claims_status
            ON emergency_dispatch_claims(status)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_emergency_dispatch_claims_lease
            ON emergency_dispatch_claims(lease_expires_at)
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

        print("Reliable dispatch claims migration: PASSED")
        print("Foreign key check: PASSED")
        print("Database integrity: PASSED")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
