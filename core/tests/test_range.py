import itertools

import pytest

from seqcarto_core.model import Placement
from seqcarto_core.placement import is_boundary, remove_range, sequence_length, slice_range

ids = itertools.count()


def make_id():
    return f"n{next(ids)}"


DOC = [
    Placement(id="a", source="film", source_start=0, source_end=100, cuts=(30, 60)),
    Placement(id="b", source="song", source_start=500, source_end=600, cuts=(550,)),
]


def test_slice_takes_the_clips_with_their_cuts():
    got = slice_range(DOC, 30, 150, make_id)
    assert [(p.source, p.source_start, p.source_end, p.cuts) for p in got] == [("film", 30, 100, (60,)), ("song", 500, 550, ())]
    assert sequence_length(got) == 120


def test_slice_of_a_whole_placement_keeps_it():
    assert slice_range(DOC, 100, 200, make_id) == [DOC[1]]


def test_remove_closes_the_gap():
    got = remove_range(DOC, 30, 150, make_id)
    assert [(p.source, p.source_start, p.source_end, p.cuts) for p in got] == [("film", 0, 30, ()), ("song", 550, 600, ())]


def test_remove_inside_one_placement_leaves_two():
    got = remove_range(DOC, 30, 60, make_id)
    assert [(p.source_start, p.source_end, p.cuts) for p in got[:2]] == [(0, 30, ()), (60, 100, ())]
    assert got[2] is DOC[1]


def test_range_outside_is_refused():
    with pytest.raises(ValueError):
        slice_range(DOC, 150, 250, make_id)
    with pytest.raises(ValueError):
        remove_range(DOC, 40, 40, make_id)


def test_boundaries():
    assert [at for at in (0, 30, 45, 60, 100, 150, 200) if is_boundary(DOC, at)] == [0, 30, 60, 100, 150, 200]
