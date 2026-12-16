from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

Token = Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{32,200}$", to_lower=True)]


class HubCreated(BaseModel):
    secret: str


class DeviceRegistration(BaseModel):
    """Fields that are left out stay as they are; null removes a token."""

    environment: Literal["sandbox", "production"]
    push_to_start_token: Token | None = None
    widget_token: Token | None = None


class ActivityRegistration(BaseModel):
    token: Token
    scene_id: int | None = None
