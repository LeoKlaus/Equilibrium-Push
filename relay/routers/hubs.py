from fastapi import APIRouter, Request, Response

from relay.auth import hash_secret, new_secret
from relay.dependencies import CurrentHubDep, SessionDep, too_many_requests
from relay.models import Hub
from relay.schemas import HubCreated

router = APIRouter(prefix="/hubs", tags=["hubs"])


@router.post("", status_code=201)
def create_hub(session: SessionDep, request: Request) -> HubCreated:
    address = request.client.host if request.client else "unknown"
    if not request.app.state.signup_limiter.allow(address):
        raise too_many_requests(request.app.state.signup_limiter, address)

    secret = new_secret()
    session.add(Hub(key_hash=hash_secret(secret)))
    session.commit()
    return HubCreated(secret=secret)


@router.delete("/me", status_code=204)
def delete_hub(hub: CurrentHubDep, session: SessionDep) -> Response:
    session.delete(hub)
    session.commit()
    return Response(status_code=204)
