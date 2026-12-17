import pytest
from sqlmodel import Session, select

from relay import service
from relay.models import Activity, Control, Device

A, B, C, D, E = "a" * 64, "b" * 64, "c" * 64, "d" * 64, "e" * 64


def by_token(apns) -> dict[str, dict]:
    return {m.token: m.payload["aps"] for m in apns.sent}


def stored(client, model):
    with Session(client.app.state.engine) as session:
        return list(session.exec(select(model)))


def test_notify_needs_the_secret(client):
    assert client.post("/notify", json={"event": "scene.started"}).status_code == 401
    assert client.post("/notify", json={"event": "scene.started"}, headers={"Authorization": "Bearer x"}).status_code == 401


@pytest.mark.parametrize("event", ["scene.paused", "scene.starting", "scene.stopping", "started", ""])
def test_unknown_events_are_rejected(account, event):
    assert account.notify(event).status_code == 422


def test_started_starts_the_activity_and_reloads_widgets(account, apns):
    account.put_device(push_to_start_token=A, widget_token=B)

    response = account.notify("scene.started", scene_id=3, scene_name="Watch TV", hub_name="Living Room")

    assert response.json() == {
        "live_activity": {"sent": 1, "failed": 0, "removed": 0},
        "widgets": {"sent": 1, "failed": 0, "removed": 0},
        "controls": {"sent": 0, "failed": 0, "removed": 0},
    }
    message = next(m for m in apns.sent if m.token == A)
    assert (message.token, message.push_type, message.priority, message.expiration) == (A, "liveactivity", 10, 0)
    assert next(m for m in apns.sent if m.token == B).push_type == "widgets"
    aps = message.payload["aps"]
    assert aps["event"] == "start"
    assert aps["attributes-type"] == "SceneActivityAttributes"
    assert aps["alert"] == {"title": "", "body": ""}
    assert aps["attributes"] == {}
    assert aps["content-state"] == {
        "sceneId": 3,
        "sceneName": "Watch TV",
        "hubName": "Living Room",
        "status": "active",
    }


def test_started_updates_an_activity_that_is_already_there_and_reloads_widgets(account, apns):
    account.put_device(push_to_start_token=A, widget_token=B)
    account.put_activity(token=C)

    response = account.notify("scene.started", scene_id=3, scene_name="Watch TV")

    assert response.json()["live_activity"]["sent"] == 1
    assert response.json()["widgets"]["sent"] == 1
    sent = {m.token: m for m in apns.sent}
    assert set(sent) == {B, C}
    update = sent[C]
    assert (update.priority, update.expiration) == (5, 0)
    assert update.payload["aps"]["event"] == "update"
    assert update.payload["aps"]["content-state"]["status"] == "active"
    assert "attributes-type" not in update.payload["aps"]
    assert "alert" not in update.payload["aps"]
    widget = sent[B]
    assert (widget.push_type, widget.payload, widget.collapse_id) == ("widgets", {"aps": {"content-changed": True}}, "widgets")


def test_stopped_ends_the_activity_and_reloads_widgets(account, apns):
    account.put_device(widget_token=B)
    account.put_activity(token=C)

    account.notify("scene.stopped", scene_id=3)

    sent = {m.token: m for m in apns.sent}
    assert set(sent) == {B, C}
    end = sent[C]
    assert end.payload["aps"]["event"] == "end"
    assert end.payload["aps"]["dismissal-date"] == end.payload["aps"]["timestamp"]
    assert end.payload["aps"]["content-state"]["status"] == "stopped"
    assert (end.priority, end.expiration > 0) == (10, True)



def test_updates_only_reach_activities_of_that_scene(account, apns):
    account.put_device()
    account.put_activity("act1", token=A, scene_id=1)
    account.put_activity("act2", token=B, scene_id=2)
    account.put_activity("act3", token=C)

    account.notify("scene.started", scene_id=1)

    assert {m.token for m in apns.sent} == {A, C}


def test_without_a_scene_id_every_activity_is_updated(account, apns):
    account.put_device()
    account.put_activity("act1", token=A, scene_id=1)
    account.put_activity("act2", token=B, scene_id=2)

    account.notify("scene.started")

    assert {m.token for m in apns.sent} == {A, B}


def test_an_empty_scene_id_counts_as_none(account, apns):
    account.put_device()
    account.put_activity(token=A, scene_id=1)

    assert account.notify("scene.started", scene_id="").status_code == 200
    assert len(apns.sent) == 1


def test_starting_on_a_device_that_shows_the_activity_updates_it(account, apns):
    account.put_device("phone", push_to_start_token=A)
    account.put_device("ipad", push_to_start_token=B)
    account.put_activity("act1", "phone", token=C, scene_id=3)

    account.notify("scene.started", scene_id=3, scene_name="Watch TV")

    assert {m.token: m.payload["aps"]["event"] for m in apns.sent} == {B: "start", C: "update"}


def test_each_device_uses_its_own_environment(account, apns):
    account.put_device("phone", widget_token=A, environment="sandbox")
    account.put_device("ipad", widget_token=B, environment="production")

    account.notify("scene.started")

    assert {m.token: m.environment for m in apns.sent} == {A: "sandbox", B: "production"}


def test_other_hubs_are_not_touched(client, account, apns):
    other = type(account)(client)
    account.put_device(widget_token=A)
    other.put_device(widget_token=B)

    account.notify("scene.started")

    assert [m.token for m in apns.sent] == [A]


def test_dead_tokens_are_forgotten_and_counted(client, account, apns):
    from relay.apns import ApnsResult

    account.put_device("phone", push_to_start_token=A, widget_token=B)
    account.put_device("ipad", push_to_start_token=C)
    account.put_activity("act1", "phone", token=D)
    apns.results[B] = ApnsResult(410, "Unregistered")
    apns.results[D] = ApnsResult(400, "BadDeviceToken")

    body = account.notify("scene.started").json()

    assert body["live_activity"] == {"sent": 1, "failed": 1, "removed": 1}
    assert body["widgets"] == {"sent": 0, "failed": 1, "removed": 1}
    assert {d.device_id: (d.push_to_start_token, d.widget_token) for d in stored(client, Device)} == {
        "phone": (A, None),
        "ipad": (C, None),
    }
    assert stored(client, Activity) == []


def test_other_failures_keep_the_token(client, account, apns):
    from relay.apns import ApnsResult

    account.put_device(widget_token=A)
    apns.results[A] = ApnsResult(403, "InvalidProviderToken")

    body = account.notify("scene.started").json()

    assert body["widgets"] == {"sent": 0, "failed": 1, "removed": 0}
    assert stored(client, Device)[0].widget_token == A


def test_nothing_registered_sends_nothing(account, apns):
    assert account.notify("scene.started").status_code == 200
    assert apns.sent == []


def test_without_apns_configuration_notify_answers_503(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from relay.app import create_app

    for name in ("APNS_KEY_ID", "APNS_TEAM_ID", "APNS_BUNDLE_ID", "APNS_KEY_PATH"):
        monkeypatch.delenv(name, raising=False)

    with TestClient(create_app(tmp_path / "relay.db")) as client:
        secret = client.post("/hubs").json()["secret"]
        response = client.post("/notify", json={"event": "scene.started"}, headers={"Authorization": f"Bearer {secret}"})
        assert response.status_code == 503


def test_an_activity_registering_late_is_caught_up_with_the_latest_event(account, apns, monkeypatch):
    monkeypatch.setattr(service, "_last_events", {})
    account.put_device(push_to_start_token=A)
    account.notify("scene.started", scene_id=3, scene_name="TV")
    account.notify("scene.stopped", scene_id=3, scene_name="TV")
    assert [m.token for m in apns.sent] == [A]

    account.put_activity(token=B, scene_id=3)

    assert apns.sent[-1].token == B
    assert apns.sent[-1].payload["aps"]["event"] == "end"


def test_an_activity_registering_after_the_scene_stopped_is_ended(account, apns, monkeypatch):
    monkeypatch.setattr(service, "_last_events", {})
    account.put_device(push_to_start_token=A)
    account.notify("scene.started", scene_id=3)
    account.notify("scene.stopped", scene_id=3)

    account.put_activity(token=B, scene_id=3)

    assert apns.sent[-1].token == B
    assert apns.sent[-1].payload["aps"]["event"] == "end"


def test_nothing_is_sent_to_an_activity_that_was_just_started(account, apns, monkeypatch):
    monkeypatch.setattr(service, "_last_events", {})
    account.put_device(push_to_start_token=A)
    account.notify("scene.started", scene_id=3)

    account.put_activity(token=B, scene_id=3)

    assert [m.token for m in apns.sent] == [A]


def test_old_or_other_scene_events_are_not_replayed(account, apns, monkeypatch):
    monkeypatch.setattr(service, "_last_events", {})
    monkeypatch.setattr(service, "LAST_EVENT_MAX_AGE", 0)
    account.put_device(push_to_start_token=A)
    account.notify("scene.started", scene_id=3)

    account.put_activity(token=B, scene_id=3)

    assert [m.token for m in apns.sent] == [A]


def test_an_activity_of_another_scene_is_not_caught_up(account, apns, monkeypatch):
    monkeypatch.setattr(service, "_last_events", {})
    account.put_device()
    account.notify("scene.started", scene_id=3)

    account.put_activity(token=B, scene_id=4)

    assert apns.sent == []


def test_an_ended_activity_is_forgotten_so_the_next_start_creates_a_new_one(account, apns, client):
    account.put_device(push_to_start_token=A)
    account.put_activity(token=B, scene_id=3)

    account.notify("scene.stopped", scene_id=3)
    assert stored(client, Activity) == []

    apns.sent.clear()
    account.notify("scene.started", scene_id=3)
    (message,) = apns.sent
    assert (message.token, message.payload["aps"]["event"]) == (A, "start")


def test_a_new_scene_replaces_the_remembered_event_of_the_previous_one(account, apns, monkeypatch):
    monkeypatch.setattr(service, "_last_events", {})
    account.put_device()

    account.notify("scene.stopped", scene_id=3)
    account.notify("scene.started", scene_id=4)
    account.put_activity(token=B, scene_id=4)

    assert apns.sent == []


def test_controls_are_reloaded_with_their_own_push(account, apns):
    account.put_device("phone", environment="sandbox")
    account.put_controls("phone", [A, B])

    response = account.notify("scene.started", scene_id=3)

    assert response.json()["controls"] == {"sent": 2, "failed": 0, "removed": 0}
    sent = {m.token: m for m in apns.sent}
    assert (sent[A].push_type, sent[A].payload, sent[A].priority, sent[A].environment) == (
        "controls",
        {"aps": {"content-changed": True}},
        5,
        "sandbox",
    )
    assert set(sent) == {A, B}


def test_registering_controls_replaces_the_previous_ones(client, account):
    account.put_device()
    account.put_controls("phone", [A, B])
    account.put_controls("phone", [B, C, C])

    assert sorted(c.token for c in stored(client, Control)) == [B, C]


def test_controls_need_a_registered_device(account):
    assert account.put_controls("phone", [A]) == 404


def test_dead_control_tokens_are_forgotten(client, account, apns):
    from relay.apns import ApnsResult

    account.put_device()
    account.put_controls("phone", [A, B])
    apns.results[A] = ApnsResult(410, "Unregistered")

    body = account.notify("scene.stopped").json()

    assert body["controls"] == {"sent": 1, "failed": 1, "removed": 1}
    assert [c.token for c in stored(client, Control)] == [B]


def test_controls_of_other_hubs_are_not_reloaded(client, account, apns):
    other = type(account)(client)
    account.put_device()
    other.put_device()
    account.put_controls("phone", [A])
    other.put_controls("phone", [B])

    account.notify("scene.started")

    assert [m.token for m in apns.sent] == [A]
