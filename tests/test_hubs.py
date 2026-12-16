from sqlmodel import Session, select

from relay.auth import hash_secret
from relay.models import Hub


def create_hub(client) -> str:
    return client.post("/hubs").json()["secret"]


def bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def test_create_hub_returns_a_new_secret_each_time(client):
    assert create_hub(client) != create_hub(client)


def test_only_the_hash_of_the_secret_is_stored(client):
    secret = create_hub(client)
    with Session(client.app.state.engine) as session:
        assert [hub.key_hash for hub in session.exec(select(Hub))] == [hash_secret(secret)]


def test_delete_hub_removes_access(client):
    secret = create_hub(client)
    assert client.delete("/hubs/me", headers=bearer(secret)).status_code == 204
    assert client.delete("/hubs/me", headers=bearer(secret)).status_code == 401


def test_other_hubs_are_untouched(client):
    first, second = create_hub(client), create_hub(client)
    client.delete("/hubs/me", headers=bearer(first))
    assert client.delete("/hubs/me", headers=bearer(second)).status_code == 204


def test_missing_or_wrong_credentials_get_401(client):
    create_hub(client)
    for headers in ({}, bearer("wrong"), {"Authorization": "Bearer "}, {"Authorization": "Basic abc"}, {"Authorization": "x"}):
        response = client.delete("/hubs/me", headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
