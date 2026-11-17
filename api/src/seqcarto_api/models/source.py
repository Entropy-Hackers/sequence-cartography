from __future__ import annotations

import enum
import uuid

from sqlalchemy import BigInteger, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, IdMixin, TimestampMixin, str_enum


class SourceProfile(str, enum.Enum):
    VIDEO = "video"
    # RNA = "rna", LIBRETTO = "libretto", SCORE = "score" -- added when their
    # importers/renderers exist (architecture.md section 7); the column
    # already carries the full set of values a profile-agnostic core needs.


class SourceStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    VALIDATING = "validating"
    READY = "ready"
    INVALID = "invalid"


class DerivativeKind(str, enum.Enum):
    PROXY = "proxy"
    FRAME_TIMESTAMPS = "frame_timestamps"
    STRIPE_TILE = "stripe_tile"
    OM_TILE = "om_tile"
    ICON = "icon"
    """One padded, small spiral render per source, for the Atlas grid."""


class SourceAsset(IdMixin, TimestampMixin, Base):
    """An immutable imported source. Never edited in place -- a new
    import creates a new SourceAsset; see Bauprompt section 3: 'Trenne
    die Adresse in der Quelle von der Adresse in der bearbeiteten
    Sequenz.'"""

    __tablename__ = "source_assets"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    profile: Mapped[SourceProfile] = mapped_column(str_enum(SourceProfile, name="source_profile"))
    status: Mapped[SourceStatus] = mapped_column(
        str_enum(SourceStatus, name="source_status"), default=SourceStatus.UPLOADED
    )
    original_filename: Mapped[str] = mapped_column(String(512))
    length: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    """Length in the profile's own unit (ms for video) -- set once probing completes."""
    checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    storage_key: Mapped[str] = mapped_column(String(1024))
    """Where the original lives in storage (not a public URL)."""
    reference_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    """The URL it was imported from, if any -- kept for provenance, never re-fetched implicitly."""

    project: Mapped["Project"] = relationship(back_populates="source_assets")  # noqa: F821
    derivatives: Mapped[list["SourceDerivative"]] = relationship(back_populates="source", cascade="all, delete-orphan")
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(back_populates="source", cascade="all, delete-orphan")  # noqa: F821


class SourceDerivative(IdMixin, TimestampMixin, Base):
    __tablename__ = "source_derivatives"

    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_assets.id"))
    kind: Mapped[DerivativeKind] = mapped_column(str_enum(DerivativeKind, name="derivative_kind"))
    storage_key: Mapped[str] = mapped_column(String(1024))
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    """Kind-specific metadata, e.g. a stripe tile's {tile_index, frame_start, frame_end}."""

    source: Mapped[SourceAsset] = relationship(back_populates="derivatives")
