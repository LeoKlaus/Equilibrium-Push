from datetime import UTC, datetime

from sqlalchemy import ForeignKeyConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Hub(SQLModel, table=True):
    __tablename__ = "hubs"

    key_hash: str = Field(primary_key=True)
    created_at: datetime = Field(default_factory=utcnow)
    touched_at: datetime = Field(default_factory=utcnow)


class Device(SQLModel, table=True):
    """One app install connected to a hub. `device_id` is chosen by the app."""

    __tablename__ = "devices"

    hub_key_hash: str = Field(primary_key=True, foreign_key="hubs.key_hash", ondelete="CASCADE")
    device_id: str = Field(primary_key=True)
    environment: str  # "sandbox" for Xcode builds, "production" for TestFlight and the App Store
    push_to_start_token: str | None = None
    widget_token: str | None = None
    updated_at: datetime = Field(default_factory=utcnow)


class Control(SQLModel, table=True):
    """A control in Control Center. Each one the user adds has its own push token."""

    __tablename__ = "controls"
    __table_args__ = (
        ForeignKeyConstraint(
            ["hub_key_hash", "device_id"],
            ["devices.hub_key_hash", "devices.device_id"],
            ondelete="CASCADE",
        ),
    )

    hub_key_hash: str = Field(primary_key=True)
    device_id: str = Field(primary_key=True)
    token: str = Field(primary_key=True)


class Activity(SQLModel, table=True):
    """A running Live Activity and the token that updates it."""

    __tablename__ = "activities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["hub_key_hash", "device_id"],
            ["devices.hub_key_hash", "devices.device_id"],
            ondelete="CASCADE",
        ),
    )

    hub_key_hash: str = Field(primary_key=True)
    device_id: str = Field(primary_key=True)
    activity_id: str = Field(primary_key=True)
    token: str
    scene_id: int | None = None
    updated_at: datetime = Field(default_factory=utcnow)
