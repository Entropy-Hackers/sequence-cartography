"""Builds the section hierarchy from a sequence's StructureTags, per
Bauprompt_Sequenzrolle_und_Leseseite.md section 4:

1. Sort tags by position, then by ordinal, then by level ascending
   (coarsest first).
2. A level-k tag closes every open section at level k or deeper, at
   that position. It opens its own section under the nearest still-open
   coarser (lower-level) section, or at the root.
3. A finer tag lets its coarser parent keep running.
4. The last open sections end at the sequence's end. Skipped levels
   and an unlabelled lead-in before the first tag are both allowed.
5. At most one start mark per level per (position, ordinal); duplicate
   ids, conflicting/invalid values and out-of-range positions are
   reported, not silently dropped.

Deviation from Bauprompt section 4/5 (agreed 2026-11-19): several start
marks may share a position, ordered by `ordinal` -- several paragraphs
in a row with no sequence content between them (empty or text-only
paragraphs), like empty lines in a text. A tag may also sit exactly at
the sequence end (empty paragraphs after the last content); such
sections, like any between same-position tags, have zero length.
"""

from __future__ import annotations

from .model import Section, StructureTag


class HierarchyError(ValueError):
    """Raised for duplicate ids, a duplicate level at one (position,
    ordinal), or a tag outside [0, sequence_length] -- the import-report-worthy
    conditions section 4/5 asks to surface, not swallow."""


def build_hierarchy(tags: list[StructureTag], sequence_length: int) -> list[Section]:
    if sequence_length <= 0:
        raise HierarchyError(f"sequence_length must be positive, got {sequence_length}")

    seen_ids: set[str] = set()
    for tag in tags:
        if tag.id in seen_ids:
            raise HierarchyError(f"duplicate tag id {tag.id!r}")
        seen_ids.add(tag.id)
        if tag.at > sequence_length:
            raise HierarchyError(
                f"tag {tag.id!r} at position {tag.at} is after the sequence end ({sequence_length})"
            )

    ordered = sorted(tags, key=lambda t: (t.at, t.ordinal, t.level))
    seen_level_at_position: dict[tuple[int, int, int], str] = {}
    for tag in ordered:
        key = (tag.at, tag.ordinal, tag.level)
        if key in seen_level_at_position:
            raise HierarchyError(
                f"two start marks at position {tag.at}, ordinal {tag.ordinal}, level {tag.level}: "
                f"{seen_level_at_position[key]!r} and {tag.id!r}"
            )
        seen_level_at_position[key] = tag.id

    result: list[Section] = []
    # Stack of (level, index-into-result) for sections still open, coarsest first.
    open_stack: list[tuple[int, int]] = []

    def close_through(level: int, end: int) -> None:
        while open_stack and open_stack[-1][0] >= level:
            _, idx = open_stack.pop()
            closed = result[idx]
            result[idx] = Section(
                tag_id=closed.tag_id, level=closed.level, title=closed.title,
                start=closed.start, end=end, parent_index=closed.parent_index,
            )

    for tag in ordered:
        close_through(tag.level, tag.at)
        parent_index = open_stack[-1][1] if open_stack else None
        result.append(Section(
            tag_id=tag.id, level=tag.level, title=tag.title,
            start=tag.at, end=sequence_length,  # provisional; closed later or at the end
            parent_index=parent_index,
        ))
        open_stack.append((tag.level, len(result) - 1))

    close_through(level=0, end=sequence_length)  # level=0 closes everything remaining
    return result
