from pydantic import BaseModel


class UserCreated(BaseModel):
    secret: str
