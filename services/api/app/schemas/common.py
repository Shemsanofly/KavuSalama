from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Bilingual(BaseModel):
    sw: str
    en: str


class Message(BaseModel):
    message: str


class Timestamped(ORMModel):
    created_at: datetime
