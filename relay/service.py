import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sqlmodel import Session, col, select

from relay import limits
from relay.apns import ApnsMessage, ApnsSender
from relay.models import Activity, Control, Device, Hub, utcnow
from relay.payloads import ACTIONS, control_message, live_activity_message, widget_message
from relay.schemas import NotifyRequest, NotifyResult, PushCounts

logger = logging.getLogger("relay")


# A started activity registers its own token a moment after it appears, so an event can arrive before
# there's anyone to send it to. The latest event of each hub is kept (in memory only) to catch such an
# activity up when it registers.
LAST_EVENT_MAX_AGE = 120


@dataclass
class LastEvent:
    event: str
    scene_id: int | None
    content_state: dict
    at: float


_last_events: dict[str, LastEvent] = {}


def _remember(hub: Hub, request: NotifyRequest, content_state: dict) -> None:
    now = time.monotonic()
    for key in [key for key, last in _last_events.items() if now - last.at >= LAST_EVENT_MAX_AGE]:
        del _last_events[key]
    _last_events[hub.key_hash] = LastEvent(request.event, request.scene_id, content_state, now)


async def catch_up(session: Session, hub: Hub, activity: Activity, device: Device, apns: ApnsSender) -> None:
    """Sends a newly registered activity the hub's latest event, if it missed it."""
    last = _last_events.get(hub.key_hash)
    if last is None or time.monotonic() - last.at >= LAST_EVENT_MAX_AGE:
        return
    action = ACTIONS[last.event]
    if action.live_activity == "start":
        return  # The activity was just started with this very state.
    if last.scene_id is not None and activity.scene_id not in (None, last.scene_id):
        return

    now = int(time.time())
    message = live_activity_message(activity.token, device.environment, action.live_activity, last.content_state, now)
    result = await apns.send(message)
    if not result.ok:
        logger.warning(f"APNs answered {result.status} {result.reason} for a live_activity push")
        if result.token_is_dead:
            session.delete(activity)
            session.commit()
    logger.info(f"{last.event} (catch-up): {'sent' if result.ok else 'failed'}")


@dataclass
class Target:
    kind: Literal["live_activity", "widgets", "controls"]
    message: ApnsMessage
    forget: Callable[[Session], None]
    forget_when_sent: bool = False


def _forget_activity(activity: Activity) -> Callable[[Session], None]:
    return lambda session: session.delete(activity)


def _forget_control(control: Control) -> Callable[[Session], None]:
    return lambda session: session.delete(control)


def _forget_device_token(device: Device, column: str) -> Callable[[Session], None]:
    def forget(session: Session) -> None:
        setattr(device, column, None)
        session.add(device)

    return forget


def _live_activity_targets(
    session: Session, hub: Hub, request: NotifyRequest, content_state: dict, now: int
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
            live_activity_message(activity.token, device.environment, event, content_state, now),
            _forget_activity(activity),
            forget_when_sent=event == "end",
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
            message = live_activity_message(token, device.environment, "start", content_state, now)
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


def _control_targets(session: Session, hub: Hub) -> list[Target]:
    rows = session.exec(
        select(Control, Device).where(
            Control.hub_key_hash == hub.key_hash,
            Device.hub_key_hash == Control.hub_key_hash,
            Device.device_id == Control.device_id,
        )
    ).all()
    return [
        Target("controls", control_message(control.token, device.environment), _forget_control(control))
        for control, device in rows
    ]


async def dispatch(
    session: Session, hub: Hub, request: NotifyRequest, apns: ApnsSender, now: int | None = None
) -> NotifyResult:
    now = int(time.time()) if now is None else now
    action = ACTIONS[request.event]
    content_state = {
        "sceneId": request.scene_id,
        "sceneName": request.scene_name or "",
        "hubName": request.hub_name or "",
        "status": action.status,
    }

    targets = _live_activity_targets(session, hub, request, content_state, now)
    if action.reload_widgets:
        targets += _widget_targets(session, hub) + _control_targets(session, hub)

    results = await asyncio.gather(*(apns.send(target.message) for target in targets))

    counts = {"live_activity": PushCounts(), "widgets": PushCounts(), "controls": PushCounts()}
    for target, result in zip(targets, results, strict=True):
        count = counts[target.kind]
        if result.ok:
            count.sent += 1
            if target.forget_when_sent:
                target.forget(session)
            continue
        count.failed += 1
        logger.warning(f"APNs answered {result.status} {result.reason} for a {target.kind} push")
        if result.token_is_dead:
            target.forget(session)
            count.removed += 1
    logger.info(
        f"{request.event}: live activity {counts['live_activity']}, widgets {counts['widgets']}, "
        f"controls {counts['controls']}"
    )
    _remember(hub, request, content_state)
    hub.touched_at = utcnow()
    session.add(hub)
    session.commit()

    return NotifyResult(live_activity=counts["live_activity"], widgets=counts["widgets"], controls=counts["controls"])
