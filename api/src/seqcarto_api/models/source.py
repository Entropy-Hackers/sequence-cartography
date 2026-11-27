from __future__ import annotations

import enum
import uuid

from sqlalchemy import BigInteger, Float, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, IdMixin, TimestampMixin, str_enum


class SourceProfile(str, enum.Enum):
    """What the raw sequence's files are, as media; what it *is* is its kind
    (seqcarto_core.kinds, docs/konzept-sequenzarten.md)."""

    VIDEO = "video"
    AUDIO = "audio"
    DATA = "data"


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
    kind: Mapped[str] = mapped_column(String(32), default="movie", server_default="movie")
    """One of seqcarto_core.kinds; the same as its project's."""
    status: Mapped[SourceStatus] = mapped_column(
        str_enum(SourceStatus, name="source_status"), default=SourceStatus.UPLOADED
    )
    original_filename: Mapped[str] = mapped_column(String(512))
    length: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    """Length in its kind's unit (ms for films and music, bases for a genome,
    ...), a whole number -- set once probing completes."""
    frame_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    """A film's frames per second, as the analysis measured it; the editor
    steps through it frame by frame. None for other kinds."""
    checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    storage_key: Mapped[str] = mapped_column(String(1024))
    """Where the original lives in storage (not a public URL)."""
    reference_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    """The URL it was imported from, if any -- kept for provenance, never re-fetched implicitly."""

    project: Mapped["Project"] = relationship(back_populates="source_assets")  # noqa: F821
    derivatives: Mapped[list["SourceDerivative"]] = relationship(back_populates="source", cascade="all, delete-orphan")
    parts: Mapped[list["SourcePart"]] = relationship(back_populates="source", cascade="all, delete-orphan", order_by="SourcePart.ordinal")
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(back_populates="source", cascade="all, delete-orphan")  # noqa: F821


class SourceDerivative(IdMixin, TimestampMixin, Base):
    __tablename__ = "source_derivatives"

    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_assets.id"))
    kind: Mapped[DerivativeKind] = mapped_column(str_enum(DerivativeKind, name="derivative_kind"))
    storage_key: Mapped[str] = mapped_column(String(1024))
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    """Kind-specific metadata, e.g. a stripe tile's {tile_index, frame_start, frame_end}."""

    source: Mapped[SourceAsset] = relationship(back_populates="derivatives")


class SourcePart(IdMixin, TimestampMixin, Base):
    """One file of a raw sequence and the stretch of it that file holds: the
    four movements of a symphony are one raw sequence of four parts. A film
    has one part, its file."""

    __tablename__ = "source_parts"
    __table_args__ = (UniqueConstraint("source_id", "ordinal", name="uq_source_part"),)

    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_assets.id"))
    ordinal: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255), default="")
    original_filename: Mapped[str] = mapped_column(String(512))
    storage_key: Mapped[str] = mapped_column(String(1024))
    start: Mapped[int] = mapped_column(BigInteger)
    end: Mapped[int] = mapped_column(BigInteger)
    checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)

    source: Mapped[SourceAsset] = relationship(back_populates="parts")
