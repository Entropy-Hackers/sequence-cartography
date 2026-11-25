from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, IdMixin, TimestampMixin, str_enum
from .source import SourceProfile


class Sequence(IdMixin, TimestampMixin, Base):
    __tablename__ = "sequences"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    title: Mapped[str] = mapped_column(String(255))
    # Reuses the *same* Postgres enum type as SourceAsset.profile (explicit
    # matching name) -- a Sequence's profile is always one of the same
    # values a source can have, so autogenerate must see this as the one
    # shared "source_profile" type, not a second, differently-named one.
    profile: Mapped[SourceProfile] = mapped_column(str_enum(SourceProfile, name="source_profile"))
    hierarchy_profile: Mapped[dict] = mapped_column(JSON, default=dict)
    """Project-defined level names, e.g. {"1": "Akt", "2": "Szene"} (Bauprompt section 0)."""
    page: Mapped[dict] = mapped_column(JSON, default=dict)
    """Page layout: {"format": "A4", "orientation": "portrait", "marginTop": 25, ...}
    -- margins in mm; missing keys fall back to the editor's defaults (A4, 25 mm)."""
    current_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sequence_revisions.id", use_alter=True, name="fk_sequences_current_revision_id"), nullable=True
    )

    project: Mapped["Project"] = relationship(back_populates="sequences")  # noqa: F821
    revisions: Mapped[list["SequenceRevision"]] = relationship(
        back_populates="sequence", foreign_keys="SequenceRevision.sequence_id", cascade="all, delete-orphan"
    )
    styles: Mapped[list["ParagraphStyle"]] = relationship(back_populates="sequence", cascade="all, delete-orphan")
    clip_features: Mapped[list["Feature"]] = relationship(back_populates="sequence", cascade="all, delete-orphan")


class SequenceRevision(IdMixin, TimestampMixin, Base):
    """A consistent, versioned snapshot of a sequence's placements and
    tags (Bauprompt section 9): every write names its starting
    revision, and a write is rejected (409, by the API layer) rather
    than silently merged if the sequence has moved on since."""

    __tablename__ = "sequence_revisions"

    sequence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sequences.id"))
    parent_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sequence_revisions.id"), nullable=True
    )

    sequence: Mapped[Sequence] = relationship(back_populates="revisions", foreign_keys=[sequence_id])
    placements: Mapped[list["Placement"]] = relationship(
        back_populates="revision", cascade="all, delete-orphan", order_by="Placement.order_index"
    )
    tags: Mapped[list["StructureTag"]] = relationship(back_populates="revision", cascade="all, delete-orphan")


class Placement(IdMixin, TimestampMixin, Base):
    """Corresponds to seqcarto_core.model.Placement, persisted: same
    fields, plus revision_id (which revision this row belongs to) and
    order_index (since SQL rows have no inherent order -- the sequence
    position of a placement is still always *derived*, via
    seqcarto_core.placement.resolve_position over this ordered list,
    never stored)."""

    __tablename__ = "placements"

    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sequence_revisions.id"))
    order_index: Mapped[int] = mapped_column(Integer)
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_assets.id"))
    source_start: Mapped[int] = mapped_column()
    source_end: Mapped[int] = mapped_column()
    cuts: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    """Where this use of the source is cut into clips: source positions,
    ascending, strictly inside. The document's own."""

    revision: Mapped[SequenceRevision] = relationship(back_populates="placements")

    def to_core(self) -> "seqcarto_core.Placement":  # noqa: F821
        from seqcarto_core import Placement as CorePlacement

        return CorePlacement(
            id=str(self.id), source=str(self.source_id),
            source_start=self.source_start, source_end=self.source_end, cuts=tuple(self.cuts or ()),
        )


class StructureTag(IdMixin, TimestampMixin, Base):
    """Corresponds to seqcarto_core.model.StructureTag, persisted."""

    __tablename__ = "structure_tags"

    revision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sequence_revisions.id"))
    at: Mapped[int] = mapped_column()
    ordinal: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    """Order among tags at the same `at` (several paragraphs in a row --
    empty or text-only lines -- share one position)."""
    level: Mapped[int] = mapped_column(Integer)
    # The paragraph's text -- any length (was VARCHAR(255): longer
    # paragraphs failed to save).
    title: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(32), default="manual")
    style_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("paragraph_styles.id", ondelete="SET NULL"), nullable=True
    )
    """The paragraph style (target="paragraph": alignment, indent, line
    spacing, space before/after) -- None means the built-in default."""
    char_style_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("paragraph_styles.id", ondelete="SET NULL"), nullable=True
    )
    """The character style (target="character": font, size, bold, ...) of
    the paragraph's text -- None falls back to the paragraph style's own
    linked character style (its "charStyleId" attribute)."""
    style: Mapped[dict] = mapped_column(JSON, default=dict)
    """Local override on top of style_id's attributes (font/size/color/
    bold/italic/underline/align/indent/line_height) -- purely cosmetic,
    never read by build_hierarchy or to_core(), so core's StructureTag
    dataclass doesn't carry either field."""

    runs: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    """Formatting of parts of the text: [{"start", "end", "style"}], character
    ranges [start, end) of `title` with their own text attributes on top of
    the paragraph's -- formatting just the selected characters."""

    revision: Mapped[SequenceRevision] = relationship(back_populates="tags")

    def to_core(self) -> "seqcarto_core.StructureTag":  # noqa: F821
        from seqcarto_core import StructureTag as CoreStructureTag

        return CoreStructureTag(
            id=str(self.id), at=self.at, level=self.level, title=self.title, origin=self.origin, ordinal=self.ordinal
        )


class Feature(IdMixin, TimestampMixin, Base):
    __tablename__ = "features"

    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_assets.id"), nullable=True)
    sequence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sequences.id"), nullable=True)
    type: Mapped[str] = mapped_column(String(64))
    start: Mapped[int] = mapped_column()
    end: Mapped[int | None] = mapped_column(nullable=True)
    properties: Mapped[dict] = mapped_column(JSON, default=dict)
    origin: Mapped[str] = mapped_column(String(32), default="manual")
    style_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("paragraph_styles.id", ondelete="SET NULL"), nullable=True
    )
    """The character style (target="character") a clip_style Feature uses
    -- a clip is a word, so it takes character formatting (clip view,
    clip size, word spacing); its paragraph's layout comes from the
    paragraph style."""

    sequence: Mapped["Sequence | None"] = relationship(back_populates="clip_features")


class ParagraphStyle(IdMixin, TimestampMixin, Base):
    """A named, reusable formatting preset for a paragraph of text or of
    clips. Sequence-scoped like Feature (not revision-scoped like
    StructureTag), so a style survives every revision fork untouched --
    editing it here is exactly what should propagate to every paragraph
    that references it, text and clip paragraphs alike."""

    __tablename__ = "paragraph_styles"

    sequence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sequences.id", ondelete="CASCADE"))
    target: Mapped[str] = mapped_column(String(16))
    """"paragraph" (Absatz: align/indent/lineSpacing/spaceBefore/spaceAfter,
    plus charStyleId linking a default character style) or "character"
    (Zeichen: font/size/bold/italic/... for text, clipView/clipSize for
    clips, letterSpacing/wordSpacing in percent)."""
    name: Mapped[str] = mapped_column(String(255))
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    """See `target`."""

    sequence: Mapped[Sequence] = relationship(back_populates="styles")
