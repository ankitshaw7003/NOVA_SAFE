
from app.core.security import hash_password
from app.models.user import User


TEST_USER = {
    "name": "NOVA Test User",
    "email": "nova.test@example.com",
    "password": "SecureTestPassword123",
}


def register_test_user(client):
    return client.post(
        "/api/auth/register",
        json=TEST_USER,
    )


def login_test_user(client):
    return client.post(
        "/api/auth/login",
        json={
            "email": TEST_USER["email"],
            "password": TEST_USER["password"],
        },
    )


def test_user_registration(test_client):
    client, _ = test_client

    response = register_test_user(client)

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == TEST_USER["name"]
    assert data["email"] == TEST_USER["email"]
    assert data["is_active"] is True
    assert "password" not in data
    assert "hashed_password" not in data


def test_password_is_hashed(test_client):
    client, session_factory = test_client

    response = register_test_user(client)

    assert response.status_code == 201

    db = session_factory()

    try:
        user = db.query(User).filter_by(
            email=TEST_USER["email"]
        ).first()

        assert user is not None
        assert user.hashed_password != TEST_USER["password"]
    finally:
        db.close()


def test_duplicate_email_registration(test_client):
    client, _ = test_client

    first_response = register_test_user(client)
    second_response = register_test_user(client)

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_email_is_normalized(test_client):
    client, _ = test_client

    response = client.post(
        "/api/auth/register",
        json={
            **TEST_USER,
            "email": "  NOVA.TEST@EXAMPLE.COM  ",
        },
    )

    assert response.status_code == 201
    assert response.json()["email"] == TEST_USER["email"]


def test_successful_login(test_client):
    client, _ = test_client

    register_response = register_test_user(client)
    assert register_response.status_code == 201

    response = login_test_user(client)

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert isinstance(response.json()["access_token"], str)
    assert len(response.json()["access_token"]) > 20


def test_login_with_wrong_password(test_client):
    client, _ = test_client

    register_test_user(client)

    response = client.post(
        "/api/auth/login",
        json={
            "email": TEST_USER["email"],
            "password": "WrongPassword123",
        },
    )

    assert response.status_code == 401


def test_authenticated_user_profile(test_client):
    client, _ = test_client

    register_test_user(client)

    login_response = login_test_user(client)
    token = login_response.json()["access_token"]

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == TEST_USER["email"]
    assert response.json()["name"] == TEST_USER["name"]


def test_profile_without_token(test_client):
    client, _ = test_client

    response = client.get("/api/auth/me")

    assert response.status_code == 401


def test_profile_with_invalid_token(test_client):
    client, _ = test_client

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer invalid.token.value"},
    )

    assert response.status_code == 401


def test_inactive_user_cannot_login(test_client):
    client, session_factory = test_client

    db = session_factory()

    try:
        inactive_user = User(
            name="Inactive User",
            email="inactive@example.com",
            hashed_password=hash_password("InactivePassword123"),
            is_active=False,
        )

        db.add(inactive_user)
        db.commit()
    finally:
        db.close()

    response = client.post(
        "/api/auth/login",
        json={
            "email": "inactive@example.com",
            "password": "InactivePassword123",
        },
    )

    assert response.status_code == 401

