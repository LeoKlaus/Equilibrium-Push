from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlmodel import Session

from relay.auth import hash_secret
from relay.models import User


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_current_user(session: SessionDep, authorization: Annotated[str | None, Header()] = None) -> User:
    """The user whose secret is sent as `Authorization: Bearer <secret>`."""
    scheme, _, secret = (authorization or "").partition(" ")
    user = session.get(User, hash_secret(secret.strip())) if scheme.lower() == "bearer" and secret.strip() else None
    if user is None:
        raise HTTPException(401, "Invalid secret.", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]
