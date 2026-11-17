from __future__ import annotations

import enum
import uuid

from sqlalchemy import Float, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, IdMixin, TimestampMixin, str_enum


class AnalysisStatus(str, enum.Enum):
    WAITING = "waiting"
    RUNNING = "running"
    READY = "ready"
    WITH_NOTES = "with_notes"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AnalysisRun(IdMixin, TimestampMixin, Base):
    """State lives here, not in Celery's own result backend (architecture.md
    section 8): the task runner stays swappable, and status survives a
    worker restart or a switch to a different queue technology."""

    __tablename__ = "analysis_runs"

    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_assets.id"))
    kind: Mapped[str] = mapped_column(String(64))
    """e.g. 'video_probe', 'scene_detection', 'om_tiles' -- a short, stable
    task identifier, not a human label."""
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[AnalysisStatus] = mapped_column(
        str_enum(AnalysisStatus, name="analysis_status"), default=AnalysisStatus.WAITING
    )
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    source: Mapped["SourceAsset"] = relationship(back_populates="analysis_runs")  # noqa: F821
    suggestions: Mapped[list["Suggestion"]] = relationship(back_populates="analysis_run", cascade="all, delete-orphan")


class Suggestion(IdMixin, TimestampMixin, Base):
    """An AnalysisRun's candidate output -- a cut candidate today, a
    structure-tag candidate for other profiles later. Becomes a real
    StructureTag only once a human (or an explicit bulk-accept action)
    confirms it; see Bauprompt section 4."""

    __tablename__ = "suggestions"

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id"))
    kind: Mapped[str] = mapped_column(String(64), default="cut_candidate")
    position: Mapped[int] = mapped_column()
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confirmed: Mapped[bool] = mapped_column(default=False)

    analysis_run: Mapped[AnalysisRun] = relationship(back_populates="suggestions")
