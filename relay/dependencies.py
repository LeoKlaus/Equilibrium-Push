from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlmodel import Session

from relay.auth import hash_secret
from relay.models import Hub
from relay.ratelimit import RateLimiter


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_current_hub(session: SessionDep, authorization: Annotated[str | None, Header()] = None) -> Hub:
    """The hub whose secret is sent as `Authorization: Bearer <secret>`."""
    scheme, _, secret = (authorization or "").partition(" ")
    hub = session.get(Hub, hash_secret(secret.strip())) if scheme.lower() == "bearer" and secret.strip() else None
    if hub is None:
        raise HTTPException(401, "Invalid secret.", headers={"WWW-Authenticate": "Bearer"})
    return hub


CurrentHubDep = Annotated[Hub, Depends(get_current_hub)]


def too_many_requests(limiter: RateLimiter, key: str) -> HTTPException:
    return HTTPException(429, "Too many requests.", headers={"Retry-After": str(limiter.retry_after(key))})
