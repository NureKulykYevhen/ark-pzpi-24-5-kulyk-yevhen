"""Тести облікових записів і сеансів."""

from tests.conftest import API, PASSWORD

CREDENTIALS = {"email": "user@example.com", "password": PASSWORD}


def register(client, **changes):
    data = {**CREDENTIALS, "full_name": "Користувач", **changes}
    return client.post(f"{API}/auth/register", json=data)


def login(client, **changes):
    return client.post(f"{API}/auth/login", json={**CREDENTIALS, **changes})


def authorize(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_registration_hides_password(client):
    response = register(client)
    assert response.status_code == 201
    assert "password" not in response.text


def test_email_is_unique_regardless_of_case(client):
    register(client)
    response = register(client, email="USER@example.com")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


def test_login_rejects_wrong_password_and_unknown_email(client):
    register(client)
    wrong_password = login(client, password="wrong password")
    unknown_email = login(client, email="nobody@example.com")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_requests_without_valid_token_are_rejected(client):
    assert client.get(f"{API}/users/me").status_code == 401
    headers = {"Authorization": "Bearer invalid"}
    assert client.get(f"{API}/users/me", headers=headers).status_code == 401


def test_refresh_token_works_only_once(client):
    register(client)
    token = {"refresh_token": login(client).json()["refresh_token"]}
    refreshed = client.post(f"{API}/auth/refresh", json=token)
    assert refreshed.status_code == 200
    assert client.get(f"{API}/users/me", headers=authorize(refreshed.json())).status_code == 200
    assert client.post(f"{API}/auth/refresh", json=token).status_code == 401


def test_logout_revokes_access_and_refresh_tokens(client):
    register(client)
    tokens = login(client).json()
    headers = authorize(tokens)
    assert client.post(f"{API}/auth/logout", headers=headers).status_code == 204
    assert client.get(f"{API}/users/me", headers=headers).status_code == 401
    token = {"refresh_token": tokens["refresh_token"]}
    assert client.post(f"{API}/auth/refresh", json=token).status_code == 401


def test_password_change_ends_other_sessions(client):
    register(client)
    current, other = authorize(login(client).json()), authorize(login(client).json())
    data = {"current_password": PASSWORD, "new_password": "another-long-password"}
    response = client.post(f"{API}/users/me/password", json=data, headers=current)
    assert response.status_code == 204
    assert client.get(f"{API}/users/me", headers=current).status_code == 200
    assert client.get(f"{API}/users/me", headers=other).status_code == 401
    assert login(client).status_code == 401


def test_profile_update_validates_time_zone(owner):
    response = owner.patch(f"{API}/users/me", json={"time_zone": "Europe/Warsaw", "locale": "en"})
    assert response.json()["time_zone"] == "Europe/Warsaw"
    assert owner.patch(f"{API}/users/me", json={"time_zone": "Mars/Base"}).status_code == 422
    assert owner.patch(f"{API}/users/me", json={"full_name": None}).status_code == 422


def test_errors_are_localized(client):
    ukrainian = client.get(f"{API}/users/me")
    english = client.get(f"{API}/users/me", headers={"Accept-Language": "en-US,uk;q=0.5"})
    assert ukrainian.json()["error"]["message"] == "Потрібна автентифікація."
    assert english.json()["error"]["message"] == "Authentication is required."
