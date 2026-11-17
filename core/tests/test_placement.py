import itertools

import pytest

from seqcarto_core import Placement, resolve_position, sequence_length
from seqcarto_core.placement import insert


def _id_counter(prefix: str):
    counter = itertools.count(1)
    return lambda: f"{prefix}{next(counter)}"


def test_sequence_length_sums_placement_lengths():
    placements = [
        Placement(id="p1", source="s", source_start=0, source_end=10),
        Placement(id="p2", source="s", source_start=20, source_end=25),
    ]
    assert sequence_length(placements) == 15


def test_bauprompt_rna_example_resolve_position():
    """Bauprompt section 3's worked example: one source of length 36,
    two placements [4,16) and [24,36) -- total sequence length 24.
    Sequence position 12 begins the second placement, at source
    position 24."""
    placements = [
        Placement(id="p1", source="rna-demo", source_start=4, source_end=16),
        Placement(id="p2", source="rna-demo", source_start=24, source_end=36),
    ]
    assert sequence_length(placements) == 24

    first = resolve_position(placements, 0)
    assert first.placement.id == "p1" and first.source_position == 4

    boundary = resolve_position(placements, 12)
    assert boundary.placement.id == "p2"
    assert boundary.sequence_start == 12
    assert boundary.source_position == 24

    last = resolve_position(placements, 23)
    assert last.placement.id == "p2" and last.source_position == 35


def test_resolve_position_out_of_range():
    placements = [Placement(id="p1", source="s", source_start=0, source_end=10)]
    with pytest.raises(ValueError, match="outside the sequence"):
        resolve_position(placements, 10)
    with pytest.raises(ValueError, match="must be >= 0"):
        resolve_position(placements, -1)


def test_placement_rejects_non_positive_length():
    with pytest.raises(ValueError, match="positive length"):
        Placement(id="p1", source="s", source_start=10, source_end=10)
    with pytest.raises(ValueError, match="positive length"):
        Placement(id="p1", source="s", source_start=10, source_end=5)


def test_bauprompt_insert_example():
    """Bauprompt section 8's worked example exactly: a line occupies
    sequence [12,20) made of the last 3 units of one placement and the
    first 5 of the next. The clip (length 8, two exactly-cut
    placements) is inserted at position 4 of a target sequence. The
    inserted excerpt occupies [4,12); material that was at position 4
    now starts at 12."""
    # Target: a single placement [0, 20) on source "target".
    target = [Placement(id="t1", source="target", source_start=0, source_end=20)]

    # Clip: built from positions [12,20) of some other source "clip-src",
    # itself split from an underlying placement -- length 8.
    clip = [Placement(id="c1", source="clip-src", source_start=12, source_end=20)]
    assert sequence_length(clip) == 8

    result = insert(target, at=4, clip=clip, make_id=_id_counter("split"))

    assert sequence_length(result) == sequence_length(target) + sequence_length(clip)
    # [0,4) remainder, then the clip (length 8), then [4,20) remainder of the original.
    assert sequence_length(result) == 28

    at_4 = resolve_position(result, 4)
    assert at_4.placement.source == "clip-src" and at_4.source_position == 12

    at_11 = resolve_position(result, 11)  # last position still inside the clip
    assert at_11.placement.source == "clip-src" and at_11.source_position == 19

    at_12 = resolve_position(result, 12)  # first position of the original's continuation
    assert at_12.placement.source == "target" and at_12.source_position == 4


def test_insert_at_position_zero():
    target = [Placement(id="t1", source="target", source_start=0, source_end=10)]
    clip = [Placement(id="c1", source="clip", source_start=0, source_end=5)]
    result = insert(target, at=0, clip=clip, make_id=_id_counter("x"))
    assert sequence_length(result) == 15
    assert resolve_position(result, 0).placement.source == "clip"
    assert resolve_position(result, 5).placement.source == "target"


def test_insert_at_sequence_end():
    target = [Placement(id="t1", source="target", source_start=0, source_end=10)]
    clip = [Placement(id="c1", source="clip", source_start=0, source_end=5)]
    result = insert(target, at=10, clip=clip, make_id=_id_counter("x"))
    assert sequence_length(result) == 15
    assert resolve_position(result, 9).placement.source == "target"
    assert resolve_position(result, 10).placement.source == "clip"


def test_insert_rejects_out_of_range_position():
    target = [Placement(id="t1", source="target", source_start=0, source_end=10)]
    with pytest.raises(ValueError, match="outside the sequence"):
        insert(target, at=11, clip=[], make_id=_id_counter("x"))
