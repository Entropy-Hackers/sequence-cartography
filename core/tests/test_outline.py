import json
from pathlib import Path

import pytest

from seqcarto_core import Heading, build_outline, outline_level
from seqcarto_core.hierarchy import HierarchyError


def _outline(headings, length=100):
    return [(s.title, s.level, s.start, s.end, address) for s, address in build_outline(headings, length)]


def test_outline_levels_from_attribute_values():
    assert [outline_level(v) for v in (1, 4, 9, 2.0)] == [1, 4, 9, 2]
    assert [outline_level(v) for v in (None, 0, 10, -1, True, "1")] == [None] * 6


def test_act_and_scene_at_the_same_position_then_a_later_chapter():
    """Abnahme 4: several ranks at one position, later a new chapter --
    the nesting and the addresses follow the paragraph order."""
    headings = [
        Heading("akt1", at=0, ordinal=0, rank=1, title="Akt I"),
        Heading("sz1", at=0, ordinal=1, rank=2, title="Szene 1"),
        Heading("sz2", at=40, ordinal=0, rank=2, title="Szene 2"),
        Heading("akt2", at=70, ordinal=0, rank=1, title="Akt II"),
    ]
    assert _outline(headings) == [
        ("Akt I", 1, 0, 70, "1"),
        ("Szene 1", 2, 0, 40, "1.1"),
        ("Szene 2", 2, 40, 70, "1.2"),
        ("Akt II", 1, 70, 100, "2"),
    ]


def test_skipped_level_counts_among_its_siblings():
    headings = [
        Heading("a", at=0, ordinal=0, rank=1, title="A"),
        Heading("b", at=10, ordinal=0, rank=3, title="B"),
        Heading("c", at=20, ordinal=0, rank=3, title="C"),
    ]
    assert [address for *_, address in _outline(headings)] == ["1", "1.1", "1.2"]


def test_lead_in_before_the_first_heading_has_no_section():
    headings = [Heading("a", at=30, ordinal=2, rank=2, title="A")]
    assert _outline(headings) == [("A", 2, 30, 100, "1")]


def test_no_headings_no_outline():
    assert build_outline([], 100) == []


# ---- shared vectors (spec/fixtures/outline.json) ----

OUTLINE_VECTORS = json.loads((Path(__file__).resolve().parents[2] / "spec" / "fixtures" / "outline.json").read_text())


@pytest.mark.parametrize("case", OUTLINE_VECTORS["cases"], ids=lambda c: c["name"])
def test_shared_vector(case):
    headings = [Heading(h["id"], at=h["at"], ordinal=h["ordinal"], rank=h["rank"], title=h["title"]) for h in case["headings"]]
    if case.get("error"):
        with pytest.raises(HierarchyError):
            build_outline(headings, case["length"])
        return
    outline = build_outline(headings, case["length"])
    ids = [section.tag_id for section, _ in outline]
    got = [
        {
            "id": section.tag_id,
            "level": section.level,
            "start": section.start,
            "end": section.end,
            "address": address,
            "parent": None if section.parent_index is None else ids[section.parent_index],
        }
        for section, address in outline
    ]
    assert got == case["expect"]
