from datetime import UTC, datetime

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class User(SQLModel, table=True):
    __tablename__ = "users"

    key_hash: str = Field(primary_key=True)
    created_at: datetime = Field(default_factory=utcnow)
