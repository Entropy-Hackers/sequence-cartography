"""Sequence-position <-> source-position mapping over an ordered list
of Placements. A sequence has no stored position of its own: position
`p` is always derived from where `p` falls among the cumulative
lengths of the placements in order (Bauprompt section 3: "Die Position
einer Platzierung in der Sequenz ergibt sich aus den Längen der
vorhergehenden Platzierungen")."""

from __future__ import annotations

from dataclasses import dataclass

from .model import Placement


def sequence_length(placements: list[Placement]) -> int:
    return sum(p.length for p in placements)


@dataclass(frozen=True)
class ResolvedPosition:
    placement: Placement
    placement_index: int
    sequence_start: int
    """Sequence position where this placement begins."""
    source_position: int
    """The corresponding position inside `placement.source`."""


def resolve_position(placements: list[Placement], position: int) -> ResolvedPosition:
    """Map a sequence position to the placement it falls in and the
    corresponding source position. Raises ValueError if `position` is
    outside [0, sequence_length(placements))."""
    if position < 0:
        raise ValueError(f"position must be >= 0, got {position}")
    cursor = 0
    for index, placement in enumerate(placements):
        if cursor <= position < cursor + placement.length:
            return ResolvedPosition(
                placement=placement,
                placement_index=index,
                sequence_start=cursor,
                source_position=placement.source_start + (position - cursor),
            )
        cursor += placement.length
    raise ValueError(f"position {position} is outside the sequence (length {cursor})")


def insert(placements: list[Placement], at: int, clip: list[Placement], make_id: callable) -> list[Placement]:
    """Insert `clip` (an ordered list of placements with positive total
    length) at sequence position `at`, splitting the placement at that
    position if `at` falls in its middle. Matches the worked example in
    Bauprompt section 8: inserting at position 4 into a placement that
    currently occupies [0, 12) splits it into a [0,4) remainder before
    the clip and a [4,12)-shaped-but-now-relocated remainder after it.
    `make_id` generates a fresh id for a placement produced by a split
    (the two halves of a split placement must not share the original's
    id, since both now coexist in the result).
    """
    if at < 0 or at > sequence_length(placements):
        raise ValueError(f"insertion position {at} is outside the sequence")

    result: list[Placement] = []
    cursor = 0
    inserted = False
    for placement in placements:
        start, end = cursor, cursor + placement.length
        if not inserted and start <= at < end:
            if at > start:
                result.append(Placement(
                    id=make_id(), source=placement.source,
                    source_start=placement.source_start,
                    source_end=placement.source_start + (at - start),
                    cuts=tuple(c for c in placement.cuts if c < placement.source_start + (at - start)),
                ))
            result.extend(clip)
            if at < end:
                result.append(Placement(
                    id=make_id(), source=placement.source,
                    source_start=placement.source_start + (at - start),
                    source_end=placement.source_end,
                    cuts=tuple(c for c in placement.cuts if c > placement.source_start + (at - start)),
                ))
            inserted = True
        else:
            result.append(placement)
        cursor = end

    if not inserted:
        # at == sequence_length(placements): append at the end.
        result.extend(clip)

    return result


def _piece(p: Placement, start: int, end: int, make_id: callable) -> Placement:
    """The part [start, end) of placement `p`, in source positions, with
    its cuts there; the whole placement keeps its id."""
    if (start, end) == (p.source_start, p.source_end):
        return p
    return Placement(id=make_id(), source=p.source, source_start=start, source_end=end,
                     cuts=tuple(c for c in p.cuts if start < c < end))


def slice_range(placements: list[Placement], a: int, b: int, make_id: callable) -> list[Placement]:
    """The placements of sequence range [a, b), cut to it, with their cuts
    -- what copying a stretch of a document takes along."""
    if not 0 <= a < b <= sequence_length(placements):
        raise ValueError(f"range [{a}, {b}) is not inside the sequence")
    result, cursor = [], 0
    for p in placements:
        start, end = max(a, cursor), min(b, cursor + p.length)
        if start < end:
            result.append(_piece(p, p.source_start + start - cursor, p.source_start + end - cursor, make_id))
        cursor += p.length
    return result


def remove_range(placements: list[Placement], a: int, b: int, make_id: callable) -> list[Placement]:
    """The placements without sequence range [a, b): what comes after
    moves up by b - a. A placement the range lies inside becomes two."""
    if not 0 <= a < b <= sequence_length(placements):
        raise ValueError(f"range [{a}, {b}) is not inside the sequence")
    result, cursor = [], 0
    for p in placements:
        end = cursor + p.length
        if cursor < a:
            result.append(_piece(p, p.source_start, p.source_start + min(end, a) - cursor, make_id))
        if end > b:
            result.append(_piece(p, p.source_start + max(cursor, b) - cursor, p.source_end, make_id))
        cursor = end
    return result


def is_boundary(placements: list[Placement], at: int) -> bool:
    """Whether a clip begins or ends at sequence position `at`."""
    cursor = 0
    if at == 0:
        return True
    for p in placements:
        if cursor < at < cursor + p.length:
            return p.source_start + at - cursor in p.cuts
        cursor += p.length
        if cursor == at:
            return True
    return False
