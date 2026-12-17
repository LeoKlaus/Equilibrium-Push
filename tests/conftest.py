from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from relay.apns import ApnsMessage, ApnsResult
from relay.app import create_app


class FakeApns:
    def __init__(self) -> None:
        self.sent: list[ApnsMessage] = []
        self.results: dict[str, ApnsResult] = {}

    async def send(self, message: ApnsMessage) -> ApnsResult:
        self.sent.append(message)
        return self.results.get(message.token, ApnsResult(200))

    async def aclose(self) -> None:
        pass


class Account:
    """A hub with its secret, as the apps and the hub's webhook see it."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {client.post('/hubs').json()['secret']}"}

    def put_device(self, device_id="phone", **body) -> int:
        body.setdefault("environment", "production")
        return self.client.put(f"/devices/{device_id}", json=body, headers=self.headers).status_code

    def put_activity(self, activity_id="act1", device_id="phone", **body) -> int:
        body.setdefault("token", "a" * 64)
        path = f"/devices/{device_id}/activities/{activity_id}"
        return self.client.put(path, json=body, headers=self.headers).status_code

    def put_controls(self, device_id: str, tokens: list[str]) -> int:
        return self.client.put(f"/devices/{device_id}/controls", json={"tokens": tokens}, headers=self.headers).status_code

    def delete(self, path: str) -> int:
        return self.client.delete(path, headers=self.headers).status_code

    def notify(self, event: str = "scene.started", **body):
        return self.client.post("/notify", json={"event": event, **body}, headers=self.headers)


@pytest.fixture
def apns() -> FakeApns:
    return FakeApns()


@pytest.fixture
def client(tmp_path, apns) -> Iterator[TestClient]:
    with TestClient(create_app(tmp_path / "relay.db", apns)) as test_client:
        yield test_client


@pytest.fixture
def account(client) -> Account:
    return Account(client)
