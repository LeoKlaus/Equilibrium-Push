from dataclasses import dataclass
from typing import Literal

from relay.apns import ApnsMessage

# The Swift type of the Live Activity's attributes: the app has to use this name.
ATTRIBUTES_TYPE = "SceneActivityAttributes"

PRIORITY_NORMAL = 5
PRIORITY_HIGH = 10


@dataclass(frozen=True)
class Action:
    live_activity: Literal["start", "update", "end"]
    status: str
    reload_widgets: bool


# What the relay does for each of the hub's scene events.
ACTIONS: dict[str, Action] = {
    "scene.started": Action("start", "active", reload_widgets=True),
    "scene.stopped": Action("end", "stopped", reload_widgets=True),
}


def live_activity_message(
    token: str,
    environment: str,
    event: Literal["start", "update", "end"],
    content_state: dict,
    now: int,
) -> ApnsMessage:
    aps: dict = {
        "timestamp": now,
        "event": event,
        "content-state": content_state,
    }
    if event == "start":
        aps["attributes-type"] = ATTRIBUTES_TYPE
        aps["attributes"] = {}
        aps["alert"] = {"title": "", "body": ""}
    if event == "end":
        aps["dismissal-date"] = now

    return ApnsMessage(
        token=token,
        environment=environment,
        push_type="liveactivity",
        priority=PRIORITY_NORMAL if event == "update" else PRIORITY_HIGH,
        expiration=now + 3600 if event == "end" else 0,
        payload={"aps": aps},
    )


def control_message(token: str, environment: str) -> ApnsMessage:
    return ApnsMessage(
        token=token,
        environment=environment,
        push_type="controls",
        priority=PRIORITY_NORMAL,
        expiration=0,
        payload={"aps": {"content-changed": True}},
    )


def widget_message(token: str, environment: str) -> ApnsMessage:
    return ApnsMessage(
        token=token,
        environment=environment,
        push_type="widgets",
        priority=PRIORITY_NORMAL,
        expiration=0,
        payload={"aps": {"content-changed": True}},
        collapse_id="widgets",
    )
