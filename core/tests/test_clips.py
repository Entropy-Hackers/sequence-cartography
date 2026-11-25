import json
import random
from pathlib import Path

import pytest

from seqcarto_core import Placement, add_cut, clips, remove_cut, sequence_length
from seqcarto_core.placement import insert

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "spec" / "fixtures" / "clips.json").read_text())


def _place(*items):
    return [Placement(id=str(i), source=s, source_start=a, source_end=b, cuts=tuple(c)) for i, (s, a, b, *c) in enumerate(items)]


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda c: c["name"])
def test_shared_vector(case):
    placements = [Placement(id=str(i), **p) for i, p in enumerate(case["placements"])]
    got = [{"source": c.source, "source_start": c.source_start, "source_end": c.source_end, "start": c.start, "end": c.end} for c in clips(placements)]
    assert got == case["expect"]


@pytest.mark.parametrize("cuts", [(0,), (100,), (-5,), (200,), (50, 40), (50, 50)])
def test_cuts_ascend_inside(cuts):
    with pytest.raises(ValueError):
        Placement(id="x", source="a", source_start=0, source_end=100, cuts=cuts)


def test_cut_and_join():
    placements = _place(("a", 100, 200), ("b", 0, 50, 20))
    cut = add_cut(placements, 130)
    assert [(p.source, p.cuts) for p in cut] == [("a", ()), ("b", (20, 30))]
    assert remove_cut(cut, 130) == placements
    assert [p.cuts for p in add_cut(placements, 40)] == [(140,), (20,)]


@pytest.mark.parametrize("at", [-1, 0, 100, 120, 150, 151])
def test_no_cut_at_a_boundary_or_outside(at):
    with pytest.raises(ValueError):
        add_cut(_place(("a", 100, 200), ("b", 0, 50, 20)), at)


@pytest.mark.parametrize("at", [-1, 0, 50, 100, 150, 151])
def test_no_join_where_no_clips_meet(at):
    with pytest.raises(ValueError):
        remove_cut(_place(("a", 100, 200), ("b", 0, 50, 20)), at)


def test_joining_two_placements_that_follow_each_other():
    assert remove_cut(_place(("a", 0, 40, 10), ("a", 40, 90, 60)), 40) == _place(("a", 0, 90, 10, 60))
    with pytest.raises(ValueError):
        remove_cut(_place(("a", 0, 40), ("a", 41, 90)), 40)


def test_inserting_keeps_the_cuts_where_they_are():
    ids = iter("xy")
    result = insert(_place(("a", 0, 100, 30, 60)), 30, _place(("b", 0, 10, 4)), lambda: next(ids))
    assert [(p.source, p.source_start, p.source_end, p.cuts) for p in result] == [
        ("a", 0, 30, ()), ("b", 0, 10, (4,)), ("a", 30, 100, (60,)),
    ]


def test_clips_fill_the_sequence_and_every_cut_can_be_undone():
    rng = random.Random(1)
    for _ in range(200):
        placements = []
        for i in range(rng.randint(1, 4)):
            a = rng.randint(0, 50)
            b = a + rng.randint(1, 40)
            cuts = sorted(rng.sample(range(a + 1, b), rng.randint(0, min(3, b - a - 1)))) if b - a > 1 else []
            placements.append(Placement(id=str(i), source=rng.choice("ab"), source_start=a, source_end=b, cuts=tuple(cuts)))
        found = clips(placements)
        assert found[0].start == 0 and found[-1].end == sequence_length(placements)
        assert all(x.end == y.start for x, y in zip(found, found[1:]))
        boundaries = {c.start for c in found}
        for at in range(sequence_length(placements) + 1):
            if at in boundaries or at == sequence_length(placements):
                with pytest.raises(ValueError):
                    add_cut(placements, at)
            else:
                cut = add_cut(placements, at)
                assert {c.start for c in clips(cut)} == boundaries | {at}
                assert remove_cut(cut, at) == placements
