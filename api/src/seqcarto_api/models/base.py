from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TypeVar

from sqlalchemy import DateTime, Enum, Uuid, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

_E = TypeVar("_E", bound=enum.Enum)


def str_enum(enum_cls: type[_E], *, name: str) -> Enum:
    """Enum(SomeStrEnum, name=...) stores each member's *name* (e.g.
    "OWNER") by default, not its .value ("owner") -- the ORM round-trips
    this transparently so it never shows up in a test, but it leaves the
    Postgres enum type's own labels uppercase while every .value in this
    codebase is lowercase (found by inspecting the live schema, not
    assumed). values_callable makes the stored label match .value."""

    return Enum(enum_cls, name=name, values_callable=lambda e: [member.value for member in e])


class Base(DeclarativeBase):
    pass


class IdMixin:
    """UUID primary key, generated application-side so callers (API
    responses, SSE payloads, child rows referencing a not-yet-committed
    parent) always have a stable id without waiting on a round trip --
    unlike the legacy schema's separate integer id + nullable string
    uuid columns (server/app/models/movie.py), there is exactly one id
    here, and it is the primary key."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
