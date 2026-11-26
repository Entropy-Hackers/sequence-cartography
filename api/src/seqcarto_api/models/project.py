from __future__ import annotations

import enum
import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, IdMixin, TimestampMixin, str_enum


class ProjectRole(str, enum.Enum):
    OWNER = "owner"
    EDITOR = "editor"
    READER = "reader"


from seqcarto_core.kinds import IDS as KINDS  # what kind of sequences a project holds


class Project(IdMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(255))
    archived: Mapped[bool] = mapped_column(default=False)
    kind: Mapped[str] = mapped_column(String(32), default="movie", server_default="movie")
    """One of seqcarto_core.kinds."""

    members: Mapped[list["ProjectMember"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    source_assets: Mapped[list["SourceAsset"]] = relationship(back_populates="project", cascade="all, delete-orphan")  # noqa: F821
    sequences: Mapped[list["Sequence"]] = relationship(back_populates="project", cascade="all, delete-orphan")  # noqa: F821


class ProjectMember(IdMixin, TimestampMixin, Base):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    role: Mapped[ProjectRole] = mapped_column(str_enum(ProjectRole, name="project_role"))

    project: Mapped[Project] = relationship(back_populates="members")
    user: Mapped["User"] = relationship(back_populates="memberships")  # noqa: F821
