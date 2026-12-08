import sqlite3
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "nova_safe.db"


def create_backup() -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    backup_path = DATABASE_PATH.with_name(
        f"nova_safe.db.backup-before-user-devices-{timestamp}"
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

        if "users" not in existing_tables:
            raise RuntimeError(
                "users table does not exist. Migration stopped."
            )

        if "user_devices" in existing_tables:
            print("user_devices table already exists.")
            return

        backup_path = create_backup()
        print("Database backup created:", backup_path)

        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            CREATE TABLE user_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                user_id INTEGER NOT NULL,

                fcm_token VARCHAR(4096) NOT NULL,

                token_hash VARCHAR(64) NOT NULL,

                platform VARCHAR(20) NOT NULL,

                device_name VARCHAR(120) NULL,

                is_active BOOLEAN NOT NULL DEFAULT 1,

                created_at DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                last_seen_at DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                CONSTRAINT uq_user_devices_token_hash
                    UNIQUE (token_hash),

                CONSTRAINT ck_user_devices_platform
                    CHECK (
                        platform IN ('android', 'ios', 'web')
                    ),

                FOREIGN KEY(user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_user_devices_id
            ON user_devices(id)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_user_devices_user_id
            ON user_devices(user_id)
            """
        )

        connection.execute(
            """
            CREATE INDEX ix_user_devices_user_active
            ON user_devices(user_id, is_active)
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

        print("User devices migration: PASSED")
        print("Foreign key check: PASSED")
        print("Database integrity: PASSED")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
