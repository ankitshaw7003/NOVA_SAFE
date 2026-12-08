
import pytest

from app.core.config import settings
from app.services import firebase_service


@pytest.fixture(autouse=True)
def reset_firebase_cache():
    firebase_service.reset_firebase_app_for_testing()
    yield
    firebase_service.reset_firebase_app_for_testing()


def configure_enabled(monkeypatch, tmp_path):
    credentials_file = tmp_path / "credentials" / "service-account.json"
    credentials_file.parent.mkdir(parents=True)
    credentials_file.write_text("{}")

    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "FIREBASE_PROJECT_ID",
        "nova-safe-afb61",
    )
    monkeypatch.setattr(
        settings,
        "FIREBASE_CREDENTIALS_PATH",
        str(credentials_file),
    )

    return credentials_file


def test_firebase_disabled_raises_configuration_error(monkeypatch):
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", False)

    with pytest.raises(
        firebase_service.FirebaseConfigurationError,
        match="Firebase push notifications are disabled.",
    ):
        firebase_service.get_firebase_app()



def test_cached_firebase_app_is_reused(
    monkeypatch,
    tmp_path,
):
    configure_enabled(monkeypatch, tmp_path)

    fake_app = object()
    fake_certificate = object()
    initialize_calls = []

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError("No default app")),
    )

    monkeypatch.setattr(
        firebase_service.credentials,
        "Certificate",
        lambda path: fake_certificate,
    )

    def fake_initialize(certificate, options):
        initialize_calls.append((certificate, options))
        return fake_app

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "initialize_app",
        fake_initialize,
    )

    first = firebase_service.get_firebase_app()
    second = firebase_service.get_firebase_app()

    assert first is fake_app
    assert second is fake_app
    assert len(initialize_calls) == 1
    assert initialize_calls[0][0] is fake_certificate



def test_existing_firebase_app_is_reused(
    monkeypatch,
    tmp_path,
):
    configure_enabled(monkeypatch, tmp_path)

    existing_app = object()
    initialize_calls = []

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: existing_app,
    )

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "initialize_app",
        lambda *args, **kwargs: initialize_calls.append(args),
    )

    result = firebase_service.get_firebase_app()

    assert result is existing_app
    assert initialize_calls == []


def test_missing_credentials_file_raises_configuration_error(
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "FIREBASE_PROJECT_ID",
        "nova-safe-afb61",
    )
    monkeypatch.setattr(
        settings,
        "FIREBASE_CREDENTIALS_PATH",
        str(tmp_path / "missing-service-account.json"),
    )

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError("No default app")),
    )

    with pytest.raises(
        firebase_service.FirebaseConfigurationError,
        match="Firebase service-account credentials file was not found.",
    ):
        firebase_service.get_firebase_app()


def test_empty_project_id_raises_configuration_error(
    monkeypatch,
    tmp_path,
):
    configure_enabled(monkeypatch, tmp_path)

    monkeypatch.setattr(settings, "FIREBASE_PROJECT_ID", "")

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError("No default app")),
    )

    with pytest.raises(
        firebase_service.FirebaseConfigurationError,
        match="Firebase project ID is not configured.",
    ):
        firebase_service.get_firebase_app()


def test_firebase_initialization_uses_configured_project(
    monkeypatch,
    tmp_path,
):
    credentials_file = configure_enabled(monkeypatch, tmp_path)

    fake_certificate = object()
    fake_app = object()
    initialize_calls = []

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError("No default app")),
    )

    monkeypatch.setattr(
        firebase_service.credentials,
        "Certificate",
        lambda path: fake_certificate,
    )

    def fake_initialize(certificate, options):
        initialize_calls.append((certificate, options))
        return fake_app

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "initialize_app",
        fake_initialize,
    )

    result = firebase_service.get_firebase_app()

    assert result is fake_app
    assert len(initialize_calls) == 1

    certificate, options = initialize_calls[0]

    assert certificate is fake_certificate
    assert options == {"projectId": "nova-safe-afb61"}


def test_relative_credentials_path_uses_backend_base_directory(
    monkeypatch,
    tmp_path,
):
    credentials_file = (
        tmp_path
        / "credentials"
        / "firebase-service-account.json"
    )
    credentials_file.parent.mkdir(parents=True)
    credentials_file.write_text("{}")

    monkeypatch.setattr(firebase_service, "BASE_DIR", tmp_path)
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "FIREBASE_PROJECT_ID",
        "nova-safe-afb61",
    )
    monkeypatch.setattr(
        settings,
        "FIREBASE_CREDENTIALS_PATH",
        "credentials/firebase-service-account.json",
    )

    fake_app = object()
    certificate_paths = []

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError("No default app")),
    )

    monkeypatch.setattr(
        firebase_service.credentials,
        "Certificate",
        lambda path: certificate_paths.append(path) or object(),
    )

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "initialize_app",
        lambda *args, **kwargs: fake_app,
    )

    result = firebase_service.get_firebase_app()

    assert result is fake_app
    assert certificate_paths == [str(credentials_file)]


def test_initialization_failure_is_wrapped_safely(
    monkeypatch,
    tmp_path,
):
    configure_enabled(monkeypatch, tmp_path)

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError("No default app")),
    )

    monkeypatch.setattr(
        firebase_service.credentials,
        "Certificate",
        lambda path: object(),
    )

    def fail_initialization(*args, **kwargs):
        raise RuntimeError("Sensitive initialization detail")

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "initialize_app",
        fail_initialization,
    )

    with pytest.raises(
        firebase_service.FirebaseConfigurationError,
        match="Firebase Admin initialization failed.",
    ) as error:
        firebase_service.get_firebase_app()

    assert isinstance(error.value.__cause__, RuntimeError)
    assert "Sensitive initialization detail" not in str(error.value)


def test_certificate_failure_is_wrapped_safely(
    monkeypatch,
    tmp_path,
):
    configure_enabled(monkeypatch, tmp_path)

    monkeypatch.setattr(
        firebase_service.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError("No default app")),
    )

    def fail_certificate(path):
        raise ValueError("Sensitive certificate detail")

    monkeypatch.setattr(
        firebase_service.credentials,
        "Certificate",
        fail_certificate,
    )

    with pytest.raises(
        firebase_service.FirebaseConfigurationError,
        match="Firebase Admin initialization failed.",
    ) as error:
        firebase_service.get_firebase_app()

    assert isinstance(error.value.__cause__, ValueError)
    assert "Sensitive certificate detail" not in str(error.value)

