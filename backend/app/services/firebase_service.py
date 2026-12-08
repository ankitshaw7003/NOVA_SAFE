from pathlib import Path
from threading import Lock

import firebase_admin
from firebase_admin import credentials

from app.core.config import BASE_DIR, settings


class FirebaseConfigurationError(RuntimeError):
    """Raised when Firebase is not configured correctly."""


_firebase_app = None
_firebase_lock = Lock()


def get_firebase_app():
    """
    Return the initialized Firebase Admin application.

    Firebase initialization is lazy so importing this module does not
    require credentials or contact Firebase.
    """
    global _firebase_app

    if not settings.FIREBASE_ENABLED:
        raise FirebaseConfigurationError(
            "Firebase push notifications are disabled."
        )

    with _firebase_lock:
        if _firebase_app is not None:
            return _firebase_app

        try:
            existing_app = firebase_admin.get_app()
            _firebase_app = existing_app
            return _firebase_app
        except ValueError:
            pass

        credentials_path = Path(settings.FIREBASE_CREDENTIALS_PATH)

        if not credentials_path.is_absolute():
            credentials_path = BASE_DIR / credentials_path

        if not credentials_path.is_file():
            raise FirebaseConfigurationError(
                "Firebase service-account credentials file was not found."
            )

        if not settings.FIREBASE_PROJECT_ID:
            raise FirebaseConfigurationError(
                "Firebase project ID is not configured."
            )

        try:
            certificate = credentials.Certificate(str(credentials_path))

            _firebase_app = firebase_admin.initialize_app(
                certificate,
                {
                    "projectId": settings.FIREBASE_PROJECT_ID,
                },
            )
        except Exception as exc:
            raise FirebaseConfigurationError(
                "Firebase Admin initialization failed."
            ) from exc

        return _firebase_app


def reset_firebase_app_for_testing() -> None:
    """
    Reset the module-level application reference.

    Intended for isolated tests only. It does not delete a Firebase app
    already registered inside the Firebase Admin SDK.
    """
    global _firebase_app

    with _firebase_lock:
        _firebase_app = None
