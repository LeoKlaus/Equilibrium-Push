from fastapi import APIRouter, HTTPException, Request

from relay.dependencies import CurrentHubDep, SessionDep, too_many_requests
from relay.schemas import NotifyRequest, NotifyResult
from relay.service import dispatch

router = APIRouter(tags=["notify"])


@router.post("/notify")
async def notify(body: NotifyRequest, hub: CurrentHubDep, session: SessionDep, request: Request) -> NotifyResult:
    limiter = request.app.state.notify_limiter
    if not limiter.allow(hub.key_hash):
        raise too_many_requests(limiter, hub.key_hash)

    apns = request.app.state.apns
    if apns is None:
        raise HTTPException(503, "APNs isn't configured.")
    return await dispatch(session, hub, body, apns)
