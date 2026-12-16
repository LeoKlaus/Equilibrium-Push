from fastapi import APIRouter, Response

from relay.auth import hash_secret, new_secret
from relay.dependencies import CurrentUserDep, SessionDep
from relay.models import User
from relay.schemas import UserCreated

router = APIRouter(prefix="/v1/users", tags=["users"])


@router.post("", status_code=201)
def create_user(session: SessionDep) -> UserCreated:
    secret = new_secret()
    session.add(User(key_hash=hash_secret(secret)))
    session.commit()
    return UserCreated(secret=secret)


@router.delete("/me", status_code=204)
def delete_user(user: CurrentUserDep, session: SessionDep) -> Response:
    session.delete(user)
    session.commit()
    return Response(status_code=204)
