"""Profile-agnostic types for the shared sequence model.

Positions are plain integers in whatever unit the profile defines
(milliseconds for video, a zero-based base index for RNA/DNA, a word
index for a libretto, ticks for a score — see Bauprompt_Sequenzrolle_und_Leseseite.md
section 3). This package never assumes milliseconds or any other
specific unit; callers convert at the profile boundary.

All intervals are half-open: [start, end).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Placement:
    """One contiguous use of a source, in the sequence's own order.

    `source` is a source key/id, not a full asset — resolving it to
    actual bytes or metadata is the caller's job. Sequence position is
    never stored on a Placement: it is always derived from the sum of
    the lengths of the placements before it in the revision's ordered
    list (see `placement.sequence_length`/`resolve_position`).
    """

    id: str
    source: str
    source_start: int
    source_end: int
    cuts: tuple[int, ...] = ()
    """Where this use of the source is cut into clips: source positions,
    ascending, strictly inside it. They belong to the placement, so cutting
    here changes nothing in another sequence showing the same source, and
    they move along with it."""

    def __post_init__(self) -> None:
        if self.source_end <= self.source_start:
            raise ValueError(
                f"placement {self.id!r}: source_end ({self.source_end}) must be > "
                f"source_start ({self.source_start}) -- a placement must have positive length"
            )
        object.__setattr__(self, "cuts", tuple(self.cuts))
        bounds = (self.source_start, *self.cuts, self.source_end)
        if any(a >= b for a, b in zip(bounds, bounds[1:])):
            raise ValueError(f"placement {self.id!r}: cuts {self.cuts} must ascend inside [{self.source_start}, {self.source_end})")

    @property
    def length(self) -> int:
        return self.source_end - self.source_start


@dataclass(frozen=True)
class StructureTag:
    """A start mark at a sequence position, with a hierarchy level.

    Level 1 is the coarsest (e.g. "Akt"); higher numbers are finer.
    `origin` is "manual" (user-set) or "suggestion" (from an
    AnalysisRun, not yet confirmed) -- confirmation is a separate,
    explicit action, not modelled here.

    `ordinal` orders several tags at the same position: several
    paragraphs can start at one position (all but the last are empty
    or text-only -- no sequence content between them), the way a text
    can hold several empty lines in a row.
    """

    id: str
    at: int
    level: int
    title: str
    origin: str = "manual"
    ordinal: int = 0

    def __post_init__(self) -> None:
        if self.level < 1:
            raise ValueError(f"tag {self.id!r}: level must be a positive integer, got {self.level}")
        if self.at < 0:
            raise ValueError(f"tag {self.id!r}: position must be >= 0, got {self.at}")


@dataclass(frozen=True)
class Feature:
    """A point or interval with profile-specific properties, kept
    separate from the hierarchy (StructureTag) it may overlap with --
    e.g. an annotated RNA region, a recurring musical motif, a speaker
    change. `end` is None for a point feature."""

    id: str
    type: str
    start: int
    end: int | None = None
    properties: dict = field(default_factory=dict)
    origin: str = "manual"

    def __post_init__(self) -> None:
        if self.end is not None and self.end <= self.start:
            raise ValueError(
                f"feature {self.id!r}: end ({self.end}) must be > start ({self.start}) when set"
            )


@dataclass(frozen=True)
class Section:
    """One computed node of the hierarchy build_hierarchy() derives
    from a list of StructureTags -- not stored, always recomputed from
    tags + sequence length so the tree can never drift out of sync
    with its source tags."""

    tag_id: str
    level: int
    title: str
    start: int
    end: int
    parent_index: int | None
    """Index of this section's parent in the same result list, or
    None at the root. Using an index rather than a nested structure
    keeps Section itself a flat, trivially serialisable record; a
    caller that wants an actual tree can build one from this."""
