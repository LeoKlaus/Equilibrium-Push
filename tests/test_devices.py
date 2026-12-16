import pytest
from sqlmodel import Session, select

from relay.models import Activity, Device

A, B, C = "a" * 64, "b" * 64, "c" * 64


class Account:
    def __init__(self, client) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {client.post('/hubs').json()['secret']}"}

    def put_device(self, device_id="phone", **body) -> int:
        body.setdefault("environment", "production")
        return self.client.put(f"/devices/{device_id}", json=body, headers=self.headers).status_code

    def put_activity(self, activity_id="act1", device_id="phone", **body) -> int:
        body.setdefault("token", A)
        path = f"/devices/{device_id}/activities/{activity_id}"
        return self.client.put(path, json=body, headers=self.headers).status_code

    def delete(self, path: str) -> int:
        return self.client.delete(path, headers=self.headers).status_code


@pytest.fixture
def account(client) -> Account:
    return Account(client)


def devices(client) -> list[Device]:
    with Session(client.app.state.engine) as session:
        return list(session.exec(select(Device)))


def activities(client) -> list[Activity]:
    with Session(client.app.state.engine) as session:
        return list(session.exec(select(Activity)))


def test_registering_a_device(client, account):
    assert account.put_device(push_to_start_token=A, widget_token=B, environment="sandbox") == 204

    (device,) = devices(client)
    assert (device.device_id, device.environment) == ("phone", "sandbox")
    assert (device.push_to_start_token, device.widget_token) == (A, B)


def test_left_out_tokens_stay_and_null_removes_them(client, account):
    account.put_device(push_to_start_token=A, widget_token=B)

    account.put_device(widget_token=C)
    assert [(d.push_to_start_token, d.widget_token) for d in devices(client)] == [(A, C)]

    account.put_device(push_to_start_token=None)
    assert [(d.push_to_start_token, d.widget_token) for d in devices(client)] == [(None, C)]


def test_tokens_are_stored_in_lower_case(client, account):
    account.put_device(widget_token="AB" * 32)
    assert devices(client)[0].widget_token == "ab" * 32


@pytest.mark.parametrize("body", [{"widget_token": "not-hex"}, {"widget_token": "ab"}, {"environment": "staging"}])
def test_invalid_registrations_are_rejected(account, body):
    assert account.put_device(**body) == 422


def test_a_token_moves_to_the_new_device(client, account):
    account.put_device("old", widget_token=A)
    account.put_device("new", widget_token=A)
    assert {d.device_id: d.widget_token for d in devices(client)} == {"old": None, "new": A}


def test_hubs_have_separate_devices(client, account):
    other = Account(client)
    account.put_device("phone", widget_token=A)
    other.put_device("phone", widget_token=B)

    assert len(devices(client)) == 2
    assert other.delete("/devices/phone") == 204
    assert [d.widget_token for d in devices(client)] == [A]


def test_the_same_phone_can_be_registered_with_several_hubs(client, account):
    other = Account(client)
    account.put_device("phone", widget_token=A)
    other.put_device("phone", widget_token=A)
    assert [d.widget_token for d in devices(client)] == [A, A]


def test_activity_needs_a_registered_device(account):
    assert account.put_activity() == 404


def test_registering_an_activity(client, account):
    account.put_device()
    assert account.put_activity(scene_id=3) == 204

    (activity,) = activities(client)
    assert (activity.activity_id, activity.token, activity.scene_id) == ("act1", A, 3)


def test_a_new_token_replaces_the_old_one_of_an_activity(client, account):
    account.put_device()
    account.put_activity(token=A)
    account.put_activity(token=B)
    assert [a.token for a in activities(client)] == [B]


def test_an_activity_token_belongs_to_one_activity(client, account):
    account.put_device()
    account.put_activity("act1", token=A)
    account.put_activity("act2", token=A)
    assert [a.activity_id for a in activities(client)] == ["act2"]


def test_delete_activity_is_idempotent(client, account):
    account.put_device()
    account.put_activity()
    assert account.delete("/devices/phone/activities/act1") == 204
    assert account.delete("/devices/phone/activities/act1") == 204
    assert activities(client) == []


def test_deleting_a_device_removes_its_activities(client, account):
    account.put_device("phone")
    account.put_device("ipad")
    account.put_activity("act1", "phone", token=A)
    account.put_activity("act2", "ipad", token=B)

    assert account.delete("/devices/phone") == 204
    assert [a.activity_id for a in activities(client)] == ["act2"]


def test_deleting_a_hub_removes_everything(client, account):
    account.put_device()
    account.put_activity()
    assert account.delete("/hubs/me") == 204
    assert devices(client) == []
    assert activities(client) == []


def test_everything_needs_authentication(client):
    assert client.put("/devices/phone", json={"environment": "sandbox"}).status_code == 401
    assert client.put("/devices/phone/activities/a", json={}).status_code == 401
    assert client.delete("/devices/phone").status_code == 401
