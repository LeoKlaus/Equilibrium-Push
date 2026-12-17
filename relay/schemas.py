from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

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


class ControlsRegistration(BaseModel):
    """All the push tokens of the device's controls; the ones that are left out are forgotten."""
    tokens: Annotated[list[Token], Field(max_length=100)]


class NotifyRequest(BaseModel):
    """What the hub's webhook sends for a scene event."""

    event: Literal["scene.started", "scene.stopped"]
    scene_id: int | None = None
    scene_name: str | None = Field(default=None, max_length=200)
    hub_name: str | None = Field(default=None, max_length=200)

    @field_validator("scene_id", mode="before")
    @classmethod
    def _empty_scene_id(cls, value: object) -> object:
        return None if value == "" else value


class PushCounts(BaseModel):
    sent: int = 0
    failed: int = 0
    removed: int = 0


class NotifyResult(BaseModel):
    live_activity: PushCounts
    widgets: PushCounts
    controls: PushCounts
