import sqlite3
from pathlib import Path


DATABASE_PATH = Path("nova_safe.db")


def migrate():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_PATH}"
        )

    connection = sqlite3.connect(DATABASE_PATH)

    try:
        connection.execute("PRAGMA foreign_keys=OFF")

        existing_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(emergency_events)"
            ).fetchall()
        }

        if not existing_columns:
            raise RuntimeError(
                "emergency_events table does not exist."
            )

        required_columns = {
            "id",
            "user_id",
            "emergency_type",
            "confidence",
            "severity",
            "risk_level",
            "risk_score",
            "confirmed",
            "emergency_action_required",
            "latitude",
            "longitude",
            "status",
            "created_at",
        }

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(emergency_events)"
        ).fetchall()

        has_user_foreign_key = any(
            row[2] == "users"
            and row[3] == "user_id"
            and row[4] == "id"
            and row[6].upper() == "SET NULL"
            for row in foreign_keys
        )

        if (
            required_columns.issubset(existing_columns)
            and has_user_foreign_key
        ):
            print("Migration already applied.")
            return

        original_count = connection.execute(
            "SELECT COUNT(*) FROM emergency_events"
        ).fetchone()[0]

        orphaned_users = connection.execute("""
            SELECT COUNT(*)
            FROM emergency_events AS e
            LEFT JOIN users AS u ON u.id = e.user_id
            WHERE e.user_id IS NOT NULL
              AND u.id IS NULL
        """).fetchone()[0]

        if orphaned_users:
            raise RuntimeError(
                f"Found {orphaned_users} events with "
                "user IDs that do not exist. Migration stopped."
            )

        expected_old_columns = {
            "id",
            "user_id",
            "emergency_type",
            "risk_level",
            "risk_score",
            "latitude",
            "longitude",
            "status",
            "created_at",
        }

        if not expected_old_columns.issubset(existing_columns):
            raise RuntimeError(
                "Unexpected existing table schema. "
                "Migration stopped without changing the database."
            )

        connection.execute("BEGIN IMMEDIATE")

        connection.execute("""
            CREATE TABLE emergency_events_new (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NULL,
                emergency_type VARCHAR(100) NOT NULL,
                confidence FLOAT NULL,
                severity FLOAT NULL,
                risk_level VARCHAR(30) NOT NULL,
                risk_score FLOAT NOT NULL,
                confirmed BOOLEAN NULL,
                emergency_action_required BOOLEAN NULL,
                latitude FLOAT NULL,
                longitude FLOAT NULL,
                status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE',
                created_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id)
                    REFERENCES users(id)
                    ON DELETE SET NULL
            )
        """)

        connection.execute("""
            INSERT INTO emergency_events_new (
                id,
                user_id,
                emergency_type,
                confidence,
                severity,
                risk_level,
                risk_score,
                confirmed,
                emergency_action_required,
                latitude,
                longitude,
                status,
                created_at
            )
            SELECT
                id,
                user_id,
                emergency_type,
                NULL,
                NULL,
                risk_level,
                risk_score,
                NULL,
                NULL,
                latitude,
                longitude,
                status,
                created_at
            FROM emergency_events
        """)

        connection.execute(
            "DROP TABLE emergency_events"
        )

        connection.execute("""
            ALTER TABLE emergency_events_new
            RENAME TO emergency_events
        """)

        connection.execute("""
            CREATE INDEX ix_emergency_events_id
            ON emergency_events(id)
        """)

        connection.execute("""
            CREATE INDEX ix_emergency_events_user_id
            ON emergency_events(user_id)
        """)

        connection.execute("""
            CREATE INDEX ix_emergency_events_created_at
            ON emergency_events(created_at)
        """)

        migrated_count = connection.execute(
            "SELECT COUNT(*) FROM emergency_events"
        ).fetchone()[0]

        if migrated_count != original_count:
            raise RuntimeError(
                "Record count mismatch. Migration cancelled."
            )

        violations = connection.execute(
            "PRAGMA foreign_key_check(emergency_events)"
        ).fetchall()

        if violations:
            raise RuntimeError(
                f"Foreign key violations: {violations}"
            )

        connection.commit()

        connection.execute("PRAGMA foreign_keys=ON")

        print("Emergency event migration: PASSED")
        print("Records before:", original_count)
        print("Records after:", migrated_count)
        print("Foreign key check: PASSED")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
