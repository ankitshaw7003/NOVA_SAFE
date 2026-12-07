
TEST_PASSWORD = "SecureTestPassword123"


def create_user(client, name, email):
    response = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": TEST_PASSWORD,
        },
    )
    assert response.status_code == 201

    login = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": TEST_PASSWORD,
        },
    )
    assert login.status_code == 200

    token = login.json()["access_token"]

    return {
        "Authorization": f"Bearer {token}"
    }


def create_contact(client, headers, **overrides):
    data = {
        "name": "Emergency Contact",
        "phone_number": "+919876543210",
        "relationship": "Family",
        "priority": "secondary",
        "is_active": True,
    }
    data.update(overrides)

    return client.post(
        "/api/emergency-contacts",
        json=data,
        headers=headers,
    )


def test_create_emergency_contact(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact1@example.com",
    )

    response = create_contact(client, headers)

    assert response.status_code == 201
    assert response.json()["name"] == "Emergency Contact"
    assert response.json()["user_id"] > 0


def test_list_emergency_contacts(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact2@example.com",
    )

    create_contact(client, headers)
    create_contact(
        client,
        headers,
        name="Second Contact",
        phone_number="+919876543211",
    )

    response = client.get(
        "/api/emergency-contacts",
        headers=headers,
    )

    assert response.status_code == 200
    assert len(response.json()) == 2


def test_get_single_emergency_contact(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact3@example.com",
    )

    created = create_contact(client, headers)
    contact_id = created.json()["id"]

    response = client.get(
        f"/api/emergency-contacts/{contact_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["id"] == contact_id


def test_update_emergency_contact(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact4@example.com",
    )

    created = create_contact(client, headers)
    contact_id = created.json()["id"]

    response = client.patch(
        f"/api/emergency-contacts/{contact_id}",
        json={"name": "Updated Contact"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Contact"


def test_delete_emergency_contact(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact5@example.com",
    )

    created = create_contact(client, headers)
    contact_id = created.json()["id"]

    response = client.delete(
        f"/api/emergency-contacts/{contact_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["success"] is True

    check = client.get(
        f"/api/emergency-contacts/{contact_id}",
        headers=headers,
    )

    assert check.status_code == 404


def test_unauthenticated_contact_access(test_client):
    client, _ = test_client

    response = client.get("/api/emergency-contacts")

    assert response.status_code == 401


def test_user_cannot_access_another_users_contact(test_client):
    client, _ = test_client

    user_one = create_user(
        client,
        "User One",
        "owner1@example.com",
    )

    user_two = create_user(
        client,
        "User Two",
        "owner2@example.com",
    )

    created = create_contact(client, user_one)
    contact_id = created.json()["id"]

    get_response = client.get(
        f"/api/emergency-contacts/{contact_id}",
        headers=user_two,
    )

    update_response = client.patch(
        f"/api/emergency-contacts/{contact_id}",
        json={"name": "Unauthorized Update"},
        headers=user_two,
    )

    delete_response = client.delete(
        f"/api/emergency-contacts/{contact_id}",
        headers=user_two,
    )

    assert get_response.status_code == 404
    assert update_response.status_code == 404
    assert delete_response.status_code == 404


def test_duplicate_active_phone_number_rejected(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact8@example.com",
    )

    first = create_contact(
        client,
        headers,
        phone_number="+919876543210",
    )

    second = create_contact(
        client,
        headers,
        name="Duplicate Contact",
        phone_number=" +919876543210 ",
    )

    assert first.status_code == 201
    assert second.status_code == 422


def test_maximum_five_active_contacts(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact9@example.com",
    )

    for index in range(5):
        response = create_contact(
            client,
            headers,
            name=f"Contact {index}",
            phone_number=f"+9198765432{index:02d}",
        )
        assert response.status_code == 201

    sixth = create_contact(
        client,
        headers,
        name="Sixth Contact",
        phone_number="+919876543299",
    )

    assert sixth.status_code == 422


def test_maximum_two_primary_contacts(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact10@example.com",
    )

    for index in range(2):
        response = create_contact(
            client,
            headers,
            name=f"Primary {index}",
            phone_number=f"+9198765433{index:02d}",
            priority="primary",
        )
        assert response.status_code == 201

    third = create_contact(
        client,
        headers,
        name="Third Primary",
        phone_number="+919876543399",
        priority="primary",
    )

    assert third.status_code == 422


def test_inactive_contact_does_not_count_towards_limit(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact11@example.com",
    )

    for index in range(5):
        response = create_contact(
            client,
            headers,
            name=f"Active {index}",
            phone_number=f"+9198765434{index:02d}",
        )
        assert response.status_code == 201

    inactive = create_contact(
        client,
        headers,
        name="Inactive Contact",
        phone_number="+919876543499",
        is_active=False,
    )

    assert inactive.status_code == 201
    assert inactive.json()["is_active"] is False


def test_deactivate_existing_contact(test_client):
    client, _ = test_client
    headers = create_user(
        client,
        "Test User",
        "contact12@example.com",
    )

    created = create_contact(client, headers)
    contact_id = created.json()["id"]

    response = client.patch(
        f"/api/emergency-contacts/{contact_id}",
        json={"is_active": False},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is False

