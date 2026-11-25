"""The clips of a sequence: its placements, cut at their cuts. A clip is the
word on the page -- a range of one source -- and cutting or joining clips
changes nothing but where the words begin."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .model import Placement


@dataclass(frozen=True)
class Clip:
    source: str
    source_start: int
    source_end: int
    start: int
    """Sequence position where it begins."""

    @property
    def end(self) -> int:
        return self.start + self.source_end - self.source_start


def clips(placements: list[Placement]) -> list[Clip]:
    found = []
    cursor = 0
    for p in placements:
        bounds = (p.source_start, *p.cuts, p.source_end)
        for a, b in zip(bounds, bounds[1:]):
            found.append(Clip(p.source, a, b, cursor + a - p.source_start))
        cursor += p.length
    return found


def add_cut(placements: list[Placement], at: int) -> list[Placement]:
    """Cuts the clip that sequence position `at` is inside of, there."""
    cursor = 0
    for index, p in enumerate(placements):
        position = p.source_start + at - cursor
        if p.source_start < position < p.source_end:
            if position in p.cuts:
                break
            cut = replace(p, cuts=tuple(sorted((*p.cuts, position))))
            return [*placements[:index], cut, *placements[index + 1:]]
        cursor += p.length
    raise ValueError(f"position {at} is not inside a clip")


def remove_cut(placements: list[Placement], at: int) -> list[Placement]:
    """Joins the two clips meeting at sequence position `at`. Where two
    placements meet, only if the second goes on where the first ends."""
    cursor = 0
    for index, p in enumerate(placements):
        position = p.source_start + at - cursor
        if position in p.cuts:
            joined = replace(p, cuts=tuple(c for c in p.cuts if c != position))
            return [*placements[:index], joined, *placements[index + 1:]]
        cursor += p.length
        if cursor == at and index + 1 < len(placements):
            following = placements[index + 1]
            if following.source == p.source and following.source_start == p.source_end:
                joined = replace(p, source_end=following.source_end, cuts=(*p.cuts, *following.cuts))
                return [*placements[:index], joined, *placements[index + 2:]]
            raise ValueError(f"the clips meeting at {at} do not follow each other in their source")
    raise ValueError(f"position {at} is not a boundary between two clips")
