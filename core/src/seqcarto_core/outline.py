"""Outline of a sequence: the hierarchy of its headed paragraphs, with a
structure address for each section ("1", "1.2", "1.2.3").

The editor's paragraphs are StructureTags; whether a paragraph is a
heading, and at which rank, is a paragraph attribute (`outlineLevel`,
1 = coarsest, like a word processor's Gliederungsebene) -- set by its
paragraph style (H1..H4) or directly on the paragraph. Body paragraphs
have no outline level and never open a section.

An address counts a section among its siblings under the same parent,
so skipped levels (an H3 directly under an H1) still read "1.1", and an
address is reproducible from the tags alone -- it never depends on the
window, the zoom or the page layout.
"""

from __future__ import annotations

from dataclasses import dataclass

from .hierarchy import build_hierarchy
from .model import Section, StructureTag

MAX_OUTLINE_LEVEL = 9


@dataclass(frozen=True)
class Heading:
    """A paragraph that opens a section: its tag id, position, order at
    that position, outline level and text."""

    tag_id: str
    at: int
    ordinal: int
    rank: int
    title: str


def outline_level(value) -> int | None:
    """A usable outline level from a stored attribute value, else None
    (body text). 0, null, booleans and out-of-range values are body text."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    rank = int(value)
    return rank if 1 <= rank <= MAX_OUTLINE_LEVEL else None


def section_addresses(sections: list[Section]) -> list[str]:
    """One address per section of build_hierarchy's result, same order."""
    addresses: list[str] = []
    children_seen: dict[int | None, int] = {}
    for section in sections:
        count = children_seen.get(section.parent_index, 0) + 1
        children_seen[section.parent_index] = count
        prefix = addresses[section.parent_index] + "." if section.parent_index is not None else ""
        addresses.append(f"{prefix}{count}")
    return addresses


def build_outline(headings: list[Heading], sequence_length: int) -> list[tuple[Section, str]]:
    """The sections the headings open, in reading order, each with its
    address. Positions may be equal (several headings in a row -- an act
    and its first scene at the same place); their order is the paragraph
    order (`ordinal`)."""
    if not headings:
        return []
    tags = [
        StructureTag(id=h.tag_id, at=h.at, level=h.rank, title=h.title, ordinal=h.ordinal)
        for h in headings
    ]
    sections = build_hierarchy(tags, max(1, sequence_length))
    return list(zip(sections, section_addresses(sections)))
