from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, Response
from sqlmodel import Session, col, func, select

from relay import limits, service
from relay.dependencies import CurrentHubDep, SessionDep
from relay.models import Activity, Control, Device, Hub, utcnow
from relay.schemas import ActivityRegistration, ControlsRegistration, DeviceRegistration

router = APIRouter(prefix="/devices", tags=["devices"])

Id = Annotated[str, Path(min_length=1, max_length=100)]


def _release(session: Session, hub: Hub, column: str, token: str, keep: Device) -> None:
    """A token belongs to one device of a hub: a reinstall may hand it to a new device id. The same
    phone can still be registered with other hubs."""
    query = select(Device).where(Device.hub_key_hash == hub.key_hash, col(getattr(Device, column)) == token)
    for device in session.exec(query):
        if device is not keep:
            setattr(device, column, None)
            session.add(device)


@router.put("/{device_id}", status_code=204)
def put_device(device_id: Id, body: DeviceRegistration, hub: CurrentHubDep, session: SessionDep) -> Response:
    device = session.get(Device, (hub.key_hash, device_id))
    if device is None:
        count = session.exec(select(func.count()).select_from(Device).where(Device.hub_key_hash == hub.key_hash)).one()
        if count >= limits.MAX_DEVICES_PER_HUB:
            raise HTTPException(409, "Too many devices registered for this hub.")
        device = Device(hub_key_hash=hub.key_hash, device_id=device_id, environment=body.environment)
    device.environment = body.environment
    device.updated_at = utcnow()
    hub.touched_at = utcnow()
    session.add(hub)

    for column in ("push_to_start_token", "widget_token"):
        if column in body.model_fields_set:
            token = getattr(body, column)
            setattr(device, column, token)
            if token is not None:
                _release(session, hub, column, token, device)
    session.add(device)
    session.commit()
    return Response(status_code=204)


@router.delete("/{device_id}", status_code=204)
def delete_device(device_id: Id, hub: CurrentHubDep, session: SessionDep) -> Response:
    device = session.get(Device, (hub.key_hash, device_id))
    if device is not None:
        session.delete(device)
        session.commit()
    return Response(status_code=204)


@router.put("/{device_id}/controls", status_code=204)
def put_controls(device_id: Id, body: ControlsRegistration, hub: CurrentHubDep, session: SessionDep) -> Response:
    if session.get(Device, (hub.key_hash, device_id)) is None:
        raise HTTPException(404, "Unknown device: register it first.")
    tokens = set(body.tokens)
    if len(tokens) > limits.MAX_CONTROLS_PER_DEVICE:
        raise HTTPException(409, "Too many controls registered for this device.")

    for control in session.exec(select(Control).where(Control.hub_key_hash == hub.key_hash, Control.device_id == device_id)):
        if control.token in tokens:
            tokens.discard(control.token)
        else:
            session.delete(control)
    for token in tokens:
        session.add(Control(hub_key_hash=hub.key_hash, device_id=device_id, token=token))
    hub.touched_at = utcnow()
    session.add(hub)
    session.commit()
    return Response(status_code=204)


@router.put("/{device_id}/activities/{activity_id}", status_code=204)
async def put_activity(
    device_id: Id, activity_id: Id, body: ActivityRegistration, hub: CurrentHubDep, session: SessionDep, request: Request
) -> Response:
    device = session.get(Device, (hub.key_hash, device_id))
    if device is None:
        raise HTTPException(404, "Unknown device: register it first.")

    # An activity token belongs to one activity.
    for other in session.exec(select(Activity).where(Activity.hub_key_hash == hub.key_hash, Activity.token == body.token)):
        if (other.hub_key_hash, other.device_id, other.activity_id) != (hub.key_hash, device_id, activity_id):
            session.delete(other)

    activity = session.get(Activity, (hub.key_hash, device_id, activity_id))
    if activity is None:
        session.flush()
        count = session.exec(
            select(func.count())
            .select_from(Activity)
            .where(Activity.hub_key_hash == hub.key_hash, Activity.device_id == device_id)
        ).one()
        if count >= limits.MAX_ACTIVITIES_PER_DEVICE:
            raise HTTPException(409, "Too many activities registered for this device.")
        activity = Activity(hub_key_hash=hub.key_hash, device_id=device_id, activity_id=activity_id, token=body.token)
    activity.token = body.token
    activity.scene_id = body.scene_id
    activity.updated_at = utcnow()
    session.add(activity)
    session.commit()
    if request.app.state.apns is not None:
        await service.catch_up(session, hub, activity, device, request.app.state.apns)
    return Response(status_code=204)


@router.delete("/{device_id}/activities/{activity_id}", status_code=204)
def delete_activity(device_id: Id, activity_id: Id, hub: CurrentHubDep, session: SessionDep) -> Response:
    activity = session.get(Activity, (hub.key_hash, device_id, activity_id))
    if activity is not None:
        session.delete(activity)
        session.commit()
    return Response(status_code=204)
