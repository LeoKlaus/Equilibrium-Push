from sqlmodel import Session, select

from relay.auth import hash_secret
from relay.models import User


def create_user(client) -> str:
    return client.post("/v1/users").json()["secret"]


def bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def test_create_user_returns_a_new_secret_each_time(client):
    assert create_user(client) != create_user(client)


def test_only_the_hash_of_the_secret_is_stored(client):
    secret = create_user(client)
    with Session(client.app.state.engine) as session:
        assert [user.key_hash for user in session.exec(select(User))] == [hash_secret(secret)]


def test_delete_user_removes_access(client):
    secret = create_user(client)
    assert client.delete("/v1/users/me", headers=bearer(secret)).status_code == 204
    assert client.delete("/v1/users/me", headers=bearer(secret)).status_code == 401


def test_other_users_are_untouched(client):
    first, second = create_user(client), create_user(client)
    client.delete("/v1/users/me", headers=bearer(first))
    assert client.delete("/v1/users/me", headers=bearer(second)).status_code == 204


def test_missing_or_wrong_credentials_get_401(client):
    create_user(client)
    for headers in ({}, bearer("wrong"), {"Authorization": "Bearer "}, {"Authorization": "Basic abc"}, {"Authorization": "x"}):
        response = client.delete("/v1/users/me", headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
