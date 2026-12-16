from datetime import timedelta

from sqlmodel import Session, select

from relay import limits
from relay.cleanup import run_cleanup
from relay.models import Activity, Device, Hub, utcnow
from relay.ratelimit import RateLimiter
from tests.conftest import Account

A, B, C = "a" * 64, "b" * 64, "c" * 64


def test_signups_are_limited_per_address(client):
    client.app.state.signup_limiter = RateLimiter(2, 3600)

    assert [client.post("/hubs").status_code for _ in range(3)] == [201, 201, 429]
    assert int(client.post("/hubs").headers["Retry-After"]) > 0


def test_notifies_are_limited_per_hub(client, account):
    client.app.state.notify_limiter = RateLimiter(2, 60)
    other = Account(client)

    assert [account.notify().status_code for _ in range(3)] == [200, 200, 429]
    assert int(account.notify().headers["Retry-After"]) > 0
    assert other.notify().status_code == 200


def test_devices_per_hub_are_capped(client, account, monkeypatch):
    monkeypatch.setattr(limits, "MAX_DEVICES_PER_HUB", 2)

    assert account.put_device("one") == 204
    assert account.put_device("two") == 204
    assert account.put_device("three") == 409
    assert account.put_device("one", widget_token=A) == 204
    assert Account(client).put_device("three") == 204


def test_activities_per_device_are_capped(account, monkeypatch):
    monkeypatch.setattr(limits, "MAX_ACTIVITIES_PER_DEVICE", 2)
    account.put_device("phone")
    account.put_device("ipad")

    assert account.put_activity("one", token=A) == 204
    assert account.put_activity("two", token=B) == 204
    assert account.put_activity("three", token=C) == 409
    assert account.put_activity("one", token=C) == 204
    assert account.put_activity("three", "ipad", token=A) == 204


def age(client, model, minutes: float, **keys) -> None:
    """Makes a row look like it was last seen `minutes` ago."""
    with Session(client.app.state.engine) as session:
        row = session.get(model, tuple(keys.values()))
        field = "touched_at" if model is Hub else "updated_at"
        setattr(row, field, utcnow() - timedelta(minutes=minutes))
        session.add(row)
        session.commit()


def hub_key(client) -> str:
    with Session(client.app.state.engine) as session:
        return session.exec(select(Hub)).first().key_hash


def count(client, model) -> int:
    with Session(client.app.state.engine) as session:
        return len(session.exec(select(model)).all())


HOURS = 60
DAYS = 24 * HOURS


def test_cleanup_removes_old_activities_only(client, account):
    account.put_device()
    account.put_activity("old", token=A)
    account.put_activity("new", token=B)
    age(client, Activity, 13 * HOURS, a=hub_key(client), b="phone", c="old")

    result = run_cleanup(client.app.state.engine)

    assert (result.activities, result.devices, result.hubs) == (1, 0, 0)
    with Session(client.app.state.engine) as session:
        assert [a.activity_id for a in session.exec(select(Activity))] == ["new"]


def test_cleanup_removes_devices_not_seen_for_90_days_with_their_activities(client, account):
    account.put_device("old", widget_token=A)
    account.put_device("new", widget_token=B)
    account.put_activity("act", "old", token=C)
    age(client, Device, 91 * DAYS, a=hub_key(client), b="old")

    result = run_cleanup(client.app.state.engine)

    assert result.devices == 1
    with Session(client.app.state.engine) as session:
        assert [d.device_id for d in session.exec(select(Device))] == ["new"]
        assert session.exec(select(Activity)).all() == []


def test_cleanup_removes_idle_hubs_without_devices(client, account):
    other = Account(client)
    other.put_device()
    with Session(client.app.state.engine) as session:
        for hub in session.exec(select(Hub)):
            hub.touched_at = utcnow() - timedelta(days=91)
            session.add(hub)
        session.commit()

    result = run_cleanup(client.app.state.engine)

    assert result.hubs == 1
    assert count(client, Hub) == 1


def test_a_hub_with_a_recent_touch_or_devices_is_kept(client, account):
    account.put_device()
    assert run_cleanup(client.app.state.engine).hubs == 0
    assert account.notify().status_code == 200
    assert count(client, Hub) == 1


def test_notifying_and_registering_touch_the_hub(client, account):
    key = hub_key(client)
    age(client, Hub, 5 * DAYS, a=key)
    account.put_device()
    with Session(client.app.state.engine) as session:
        assert session.get(Hub, key).touched_at > utcnow() - timedelta(minutes=1)

    age(client, Hub, 5 * DAYS, a=key)
    account.notify()
    with Session(client.app.state.engine) as session:
        assert session.get(Hub, key).touched_at > utcnow() - timedelta(minutes=1)


def test_notify_ignores_activities_that_must_have_ended(client, account, apns):
    account.put_device()
    account.put_activity("old", token=A)
    account.put_activity("new", token=B)
    age(client, Activity, 13 * HOURS, a=hub_key(client), b="phone", c="old")

    account.notify("scene.stopping")

    assert [m.token for m in apns.sent] == [B]


def test_cleanup_runs_when_the_app_starts(tmp_path, apns):
    from fastapi.testclient import TestClient

    from relay.app import create_app

    path = tmp_path / "relay.db"
    with TestClient(create_app(path, apns)) as client:
        account = Account(client)
        account.put_device()
        account.put_activity(token=A)
        age(client, Activity, 13 * HOURS, a=hub_key(client), b="phone", c="act1")

    with TestClient(create_app(path, apns)) as client:
        assert count(client, Activity) == 0

