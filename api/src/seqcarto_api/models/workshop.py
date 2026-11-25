from __future__ import annotations

import uuid

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, IdMixin, TimestampMixin


class WorkshopForm(IdMixin, TimestampMixin, Base):
    """The form of a piece in the workshop (/werkstatt) as somebody set it
    by hand: its headings, each with its place, style and title."""

    __tablename__ = "workshop_forms"
    __table_args__ = (UniqueConstraint("user_id", "work", name="uq_workshop_form"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    work: Mapped[str] = mapped_column(String(64))
    form: Mapped[dict] = mapped_column(JSON)
