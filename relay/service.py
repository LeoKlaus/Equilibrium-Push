import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sqlmodel import Session, col, select

from relay import limits
from relay.apns import ApnsMessage, ApnsSender
from relay.models import Activity, Device, Hub, utcnow
from relay.payloads import ACTIONS, epoch, live_activity_message, widget_message
from relay.schemas import NotifyRequest, NotifyResult, PushCounts

logger = logging.getLogger("relay")


@dataclass
class Target:
    kind: Literal["live_activity", "widgets"]
    message: ApnsMessage
    forget: Callable[[Session], None]


def _forget_activity(activity: Activity) -> Callable[[Session], None]:
    return lambda session: session.delete(activity)


def _forget_device_token(device: Device, column: str) -> Callable[[Session], None]:
    def forget(session: Session) -> None:
        setattr(device, column, None)
        session.add(device)

    return forget


def _live_activity_targets(
    session: Session, hub: Hub, request: NotifyRequest, content_state: dict, timestamp: int, now: int
) -> list[Target]:
    action = ACTIONS[request.event]

    rows = session.exec(
        select(Activity, Device).where(
            Activity.hub_key_hash == hub.key_hash,
            Device.hub_key_hash == Activity.hub_key_hash,
            Device.device_id == Activity.device_id,
        )
    ).all()
    cutoff = utcnow() - limits.ACTIVITY_MAX_AGE
    rows = [(a, d) for a, d in rows if a.updated_at > cutoff]
    if request.scene_id is not None:
        rows = [(a, d) for a, d in rows if a.scene_id in (None, request.scene_id)]

    event = "update" if action.live_activity == "start" else action.live_activity
    targets = [
        Target(
            "live_activity",
            live_activity_message(activity.token, device.environment, event, content_state, timestamp, now),
            _forget_activity(activity),
        )
        for activity, device in rows
    ]

    if action.live_activity == "start":
        running_on = {device.device_id for _, device in rows}
        devices = session.exec(
            select(Device).where(Device.hub_key_hash == hub.key_hash, col(Device.push_to_start_token).is_not(None))
        )
        for device in devices:
            token = device.push_to_start_token
            if token is None or device.device_id in running_on:
                continue
            message = live_activity_message(token, device.environment, "start", content_state, timestamp, now)
            targets.append(Target("live_activity", message, _forget_device_token(device, "push_to_start_token")))
    return targets


def _widget_targets(session: Session, hub: Hub) -> list[Target]:
    devices = session.exec(
        select(Device).where(Device.hub_key_hash == hub.key_hash, col(Device.widget_token).is_not(None))
    )
    targets = []
    for device in devices:
        token = device.widget_token
        if token is not None:
            message = widget_message(token, device.environment)
            targets.append(Target("widgets", message, _forget_device_token(device, "widget_token")))
    return targets


async def dispatch(
    session: Session, hub: Hub, request: NotifyRequest, apns: ApnsSender, now: int | None = None
) -> NotifyResult:
    now = int(time.time()) if now is None else now
    action = ACTIONS[request.event]
    timestamp = epoch(request.timestamp) if request.timestamp else now
    content_state = {
        "sceneId": request.scene_id,
        "sceneName": request.scene_name or "",
        "hubName": request.hub_name or "",
        "status": action.status,
    }

    targets = _live_activity_targets(session, hub, request, content_state, timestamp, now)
    if action.reload_widgets:
        targets += _widget_targets(session, hub)

    results = await asyncio.gather(*(apns.send(target.message) for target in targets))

    counts = {"live_activity": PushCounts(), "widgets": PushCounts()}
    for target, result in zip(targets, results, strict=True):
        count = counts[target.kind]
        if result.ok:
            count.sent += 1
            continue
        count.failed += 1
        if result.token_is_dead:
            target.forget(session)
            count.removed += 1
        else:
            logger.warning(f"APNs answered {result.status} {result.reason} for a {target.kind} push")
    hub.touched_at = utcnow()
    session.add(hub)
    session.commit()

    return NotifyResult(live_activity=counts["live_activity"], widgets=counts["widgets"])
