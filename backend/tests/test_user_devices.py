from app.models.user_device import UserDevice


def register_user(client, name, email):
    return client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "SecureTestPassword123",
        },
    )


def login_user(client, email):
    response = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": "SecureTestPassword123",
        },
    )

    assert response.status_code == 200

    return response.json()["access_token"]


def auth_headers(token):
    return {
        "Authorization": f"Bearer {token}",
    }


def register_device_request(
    client,
    token,
    fcm_token,
    platform="android",
    device_name="Test Android",
):
    return client.post(
        "/api/devices/register",
        headers=auth_headers(token),
        json={
            "fcm_token": fcm_token,
            "platform": platform,
            "device_name": device_name,
        },
    )


def create_authenticated_user(client, name, email):
    response = register_user(client, name, email)
    assert response.status_code == 201

    token = login_user(client, email)

    return token


def test_register_device_success(test_client):
    client, session_factory = test_client

    token = create_authenticated_user(
        client,
        "Device User",
        "device.user@example.com",
    )

    fcm_token = "test_fcm_token_android_device_123456789"

    response = register_device_request(
        client,
        token,
        fcm_token,
    )

    assert response.status_code == 201

    data = response.json()

    assert data["id"] > 0
    assert data["platform"] == "android"
    assert data["device_name"] == "Test Android"
    assert data["is_active"] is True

    assert "fcm_token" not in data
    assert "token_hash" not in data

    db = session_factory()

    try:
        device = db.query(UserDevice).first()

        assert device is not None
        assert device.fcm_token == fcm_token
        assert len(device.token_hash) == 64
        assert device.is_active is True
    finally:
        db.close()


def test_register_device_requires_authentication(test_client):
    client, _ = test_client

    response = client.post(
        "/api/devices/register",
        json={
            "fcm_token": "test_fcm_token_android_device_123456789",
            "platform": "android",
            "device_name": "Test Device",
        },
    )

    assert response.status_code == 401


def test_list_devices_requires_authentication(test_client):
    client, _ = test_client

    response = client.get("/api/devices")

    assert response.status_code == 401


def test_deactivate_device_requires_authentication(test_client):
    client, _ = test_client

    response = client.delete("/api/devices/1")

    assert response.status_code == 401


def test_duplicate_registration_is_idempotent(test_client):
    client, session_factory = test_client

    token = create_authenticated_user(
        client,
        "Duplicate User",
        "duplicate.user@example.com",
    )

    fcm_token = "test_fcm_token_duplicate_device_123456789"

    first_response = register_device_request(
        client,
        token,
        fcm_token,
    )

    second_response = register_device_request(
        client,
        token,
        fcm_token,
        device_name="Updated Device Name",
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201

    assert (
        first_response.json()["id"]
        == second_response.json()["id"]
    )

    assert (
        second_response.json()["device_name"]
        == "Updated Device Name"
    )

    db = session_factory()

    try:
        devices = db.query(UserDevice).all()
        assert len(devices) == 1
    finally:
        db.close()


def test_token_cannot_be_registered_to_another_user(test_client):
    client, session_factory = test_client

    first_token = create_authenticated_user(
        client,
        "First User",
        "first.device.user@example.com",
    )

    second_token = create_authenticated_user(
        client,
        "Second User",
        "second.device.user@example.com",
    )

    fcm_token = "test_fcm_token_shared_device_123456789"

    first_response = register_device_request(
        client,
        first_token,
        fcm_token,
    )

    second_response = register_device_request(
        client,
        second_token,
        fcm_token,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409

    db = session_factory()

    try:
        devices = db.query(UserDevice).all()

        assert len(devices) == 1
        assert devices[0].user_id == 1
    finally:
        db.close()


def test_list_devices_returns_only_current_users_devices(test_client):
    client, session_factory = test_client

    first_token = create_authenticated_user(
        client,
        "List User One",
        "list.user.one@example.com",
    )

    second_token = create_authenticated_user(
        client,
        "List User Two",
        "list.user.two@example.com",
    )

    register_device_request(
        client,
        first_token,
        "test_fcm_token_user_one_device_123456789",
    )

    register_device_request(
        client,
        second_token,
        "test_fcm_token_user_two_device_123456789",
    )

    first_response = client.get(
        "/api/devices",
        headers=auth_headers(first_token),
    )

    second_response = client.get(
        "/api/devices",
        headers=auth_headers(second_token),
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    assert len(first_response.json()) == 1
    assert len(second_response.json()) == 1

    assert (
        first_response.json()[0]["id"]
        != second_response.json()[0]["id"]
    )

    for device in first_response.json() + second_response.json():
        assert "fcm_token" not in device
        assert "token_hash" not in device


def test_user_cannot_deactivate_another_users_device(test_client):
    client, session_factory = test_client

    first_token = create_authenticated_user(
        client,
        "Owner User",
        "owner.device@example.com",
    )

    second_token = create_authenticated_user(
        client,
        "Other User",
        "other.device@example.com",
    )

    register_response = register_device_request(
        client,
        first_token,
        "test_fcm_token_owner_device_123456789",
    )

    device_id = register_response.json()["id"]

    response = client.delete(
        f"/api/devices/{device_id}",
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404

    db = session_factory()

    try:
        device = db.query(UserDevice).filter_by(
            id=device_id
        ).first()

        assert device is not None
        assert device.is_active is True
    finally:
        db.close()


def test_user_can_deactivate_own_device(test_client):
    client, session_factory = test_client

    token = create_authenticated_user(
        client,
        "Deactivate User",
        "deactivate.user@example.com",
    )

    register_response = register_device_request(
        client,
        token,
        "test_fcm_token_deactivate_device_123456789",
    )

    device_id = register_response.json()["id"]

    response = client.delete(
        f"/api/devices/{device_id}",
        headers=auth_headers(token),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["device_id"] == device_id

    db = session_factory()

    try:
        device = db.query(UserDevice).filter_by(
            id=device_id
        ).first()

        assert device is not None
        assert device.is_active is False
    finally:
        db.close()


def test_deactivated_device_can_be_reactivated(test_client):
    client, session_factory = test_client

    token = create_authenticated_user(
        client,
        "Reactivate User",
        "reactivate.user@example.com",
    )

    fcm_token = "test_fcm_token_reactivate_device_123456789"

    register_response = register_device_request(
        client,
        token,
        fcm_token,
    )

    device_id = register_response.json()["id"]

    deactivate_response = client.delete(
        f"/api/devices/{device_id}",
        headers=auth_headers(token),
    )

    assert deactivate_response.status_code == 200

    reactivation_response = register_device_request(
        client,
        token,
        fcm_token,
    )

    assert reactivation_response.status_code == 201
    assert reactivation_response.json()["id"] == device_id
    assert reactivation_response.json()["is_active"] is True

    db = session_factory()

    try:
        devices = db.query(UserDevice).all()

        assert len(devices) == 1
        assert devices[0].is_active is True
    finally:
        db.close()


def test_invalid_short_token_is_rejected(test_client):
    client, _ = test_client

    token = create_authenticated_user(
        client,
        "Invalid Token User",
        "invalid.token.user@example.com",
    )

    response = register_device_request(
        client,
        token,
        "short",
    )

    assert response.status_code == 422


def test_unsupported_platform_is_rejected(test_client):
    client, _ = test_client

    token = create_authenticated_user(
        client,
        "Platform User",
        "platform.user@example.com",
    )

    response = client.post(
        "/api/devices/register",
        headers=auth_headers(token),
        json={
            "fcm_token": "test_fcm_token_platform_device_123456789",
            "platform": "windows",
            "device_name": "Windows Device",
        },
    )

    assert response.status_code == 422


def test_device_not_found_returns_404(test_client):
    client, _ = test_client

    token = create_authenticated_user(
        client,
        "Missing Device User",
        "missing.device.user@example.com",
    )

    response = client.delete(
        "/api/devices/999999",
        headers=auth_headers(token),
    )

    assert response.status_code == 404


def test_empty_device_list(test_client):
    client, _ = test_client

    token = create_authenticated_user(
        client,
        "Empty Device User",
        "empty.device.user@example.com",
    )

    response = client.get(
        "/api/devices",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json() == []
