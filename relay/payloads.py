from dataclasses import dataclass
from datetime import UTC, datetime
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
    "scene.starting": Action("start", "starting", reload_widgets=False),
    "scene.started": Action("update", "active", reload_widgets=True),
    "scene.stopping": Action("update", "stopping", reload_widgets=False),
    "scene.stopped": Action("end", "stopped", reload_widgets=True),
}


def epoch(value: datetime) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return int(value.timestamp())


def live_activity_message(
    token: str,
    environment: str,
    event: Literal["start", "update", "end"],
    content_state: dict,
    timestamp: int,
    now: int,
) -> ApnsMessage:
    aps: dict = {
        "timestamp": timestamp,
        "event": event,
        "content-state": content_state,
    }
    if event == "start":
        aps["attributes-type"] = ATTRIBUTES_TYPE
        aps["attributes"] = {}
        aps["alert"] = {"title": "", "body": ""}
    if event == "end":
        aps["dismissal-date"] = timestamp

    return ApnsMessage(
        token=token,
        environment=environment,
        push_type="liveactivity",
        priority=PRIORITY_NORMAL if event == "update" else PRIORITY_HIGH,
        expiration=now + 3600 if event == "end" else 0,
        payload={"aps": aps},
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
