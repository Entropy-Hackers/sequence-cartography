import pytest

from seqcarto_core import StructureTag, build_hierarchy
from seqcarto_core.hierarchy import HierarchyError


def test_single_level_three_tags():
    tags = [
        StructureTag(id="t1", at=0, level=1, title="A"),
        StructureTag(id="t2", at=10, level=1, title="B"),
        StructureTag(id="t3", at=20, level=1, title="C"),
    ]
    sections = build_hierarchy(tags, sequence_length=30)
    assert [(s.title, s.start, s.end, s.parent_index) for s in sections] == [
        ("A", 0, 10, None),
        ("B", 10, 20, None),
        ("C", 20, 30, None),
    ]


def test_bauprompt_rna_example():
    """The exact worked example from Bauprompt section 3: total length
    24, H1 'Teil A' and H2 'Erster Ausschnitt' both start at 0, H2
    'Zweiter Ausschnitt' starts at 12. First section [0,12), second
    [12,24), both nested under the single H1 running the whole length."""
    tags = [
        StructureTag(id="t1", at=0, level=1, title="Teil A"),
        StructureTag(id="t2", at=0, level=2, title="Erster Ausschnitt"),
        StructureTag(id="t3", at=12, level=2, title="Zweiter Ausschnitt"),
    ]
    sections = build_hierarchy(tags, sequence_length=24)
    by_title = {s.title: s for s in sections}

    assert by_title["Teil A"].start == 0 and by_title["Teil A"].end == 24
    assert by_title["Teil A"].level == 1
    assert by_title["Teil A"].parent_index is None

    assert by_title["Erster Ausschnitt"].start == 0 and by_title["Erster Ausschnitt"].end == 12
    assert by_title["Zweiter Ausschnitt"].start == 12 and by_title["Zweiter Ausschnitt"].end == 24

    h1_index = sections.index(by_title["Teil A"])
    assert by_title["Erster Ausschnitt"].parent_index == h1_index
    assert by_title["Zweiter Ausschnitt"].parent_index == h1_index


def test_finer_tag_does_not_close_coarser_parent():
    tags = [
        StructureTag(id="act", at=0, level=1, title="Akt I"),
        StructureTag(id="scene1", at=0, level=3, title="Szene 1"),
        StructureTag(id="scene2", at=5, level=3, title="Szene 2"),
    ]
    sections = build_hierarchy(tags, sequence_length=20)
    act = next(s for s in sections if s.title == "Akt I")
    scene2 = next(s for s in sections if s.title == "Szene 2")
    assert act.start == 0 and act.end == 20  # still running, untouched by level-3 tags
    assert scene2.start == 5 and scene2.end == 20


def test_coarser_tag_closes_open_finer_sections():
    tags = [
        StructureTag(id="act1", at=0, level=1, title="Akt I"),
        StructureTag(id="scene1", at=0, level=2, title="Szene 1"),
        StructureTag(id="act2", at=10, level=1, title="Akt II"),  # must close Akt I and Szene 1
    ]
    sections = build_hierarchy(tags, sequence_length=20)
    by_title = {s.title: s for s in sections}
    assert by_title["Akt I"].end == 10
    assert by_title["Szene 1"].end == 10  # closed too, even though it's a different level
    assert by_title["Akt II"].start == 10 and by_title["Akt II"].end == 20
    assert by_title["Akt II"].parent_index is None  # root, not nested under the closed Akt I


def test_skipped_levels_allowed():
    tags = [
        StructureTag(id="t1", at=0, level=1, title="Akt"),
        StructureTag(id="t2", at=5, level=4, title="Lied"),  # skips levels 2, 3
    ]
    sections = build_hierarchy(tags, sequence_length=20)
    lied = next(s for s in sections if s.title == "Lied")
    akt = next(s for s in sections if s.title == "Akt")
    assert lied.level == 4
    assert lied.parent_index == sections.index(akt)


def test_unlabelled_lead_in_before_first_tag():
    """No section covers [0, 5) here -- an unlabelled lead-in is
    allowed per section 4, not an error."""
    tags = [StructureTag(id="t1", at=5, level=1, title="Akt I")]
    sections = build_hierarchy(tags, sequence_length=20)
    assert len(sections) == 1
    assert sections[0].start == 5 and sections[0].end == 20


def test_duplicate_tag_id_rejected():
    tags = [
        StructureTag(id="dup", at=0, level=1, title="A"),
        StructureTag(id="dup", at=5, level=1, title="B"),
    ]
    with pytest.raises(HierarchyError, match="duplicate tag id"):
        build_hierarchy(tags, sequence_length=20)


def test_duplicate_level_at_same_position_rejected():
    tags = [
        StructureTag(id="t1", at=5, level=2, title="A"),
        StructureTag(id="t2", at=5, level=2, title="B"),
    ]
    with pytest.raises(HierarchyError, match="two start marks"):
        build_hierarchy(tags, sequence_length=20)


def test_tag_past_sequence_end_rejected():
    tags = [StructureTag(id="t1", at=21, level=1, title="A")]
    with pytest.raises(HierarchyError, match="after the sequence end"):
        build_hierarchy(tags, sequence_length=20)


def test_tag_exactly_at_sequence_end_is_an_empty_trailing_section():
    tags = [
        StructureTag(id="t0", at=0, level=1, title="A"),
        StructureTag(id="t1", at=20, level=1, title=""),
    ]
    sections = build_hierarchy(tags, sequence_length=20)
    assert [(s.tag_id, s.start, s.end) for s in sections] == [("t0", 0, 20), ("t1", 20, 20)]


def test_several_paragraphs_at_one_position_ordered_by_ordinal():
    """Empty lines in a row: same position, same level, told apart by
    ordinal -- all but the last are zero-length."""
    tags = [
        StructureTag(id="c", at=5, level=1, title="", ordinal=2),
        StructureTag(id="a", at=5, level=1, title="", ordinal=0),
        StructureTag(id="b", at=5, level=1, title="text only", ordinal=1),
        StructureTag(id="s", at=0, level=1, title="start"),
    ]
    sections = build_hierarchy(tags, sequence_length=20)
    assert [(s.tag_id, s.start, s.end) for s in sections] == [
        ("s", 0, 5), ("a", 5, 5), ("b", 5, 5), ("c", 5, 20),
    ]


def test_same_level_same_position_same_ordinal_still_rejected():
    tags = [
        StructureTag(id="t1", at=5, level=1, title="A", ordinal=1),
        StructureTag(id="t2", at=5, level=1, title="B", ordinal=1),
    ]
    with pytest.raises(HierarchyError, match="two start marks"):
        build_hierarchy(tags, sequence_length=20)


def test_empty_tags_gives_no_sections():
    assert build_hierarchy([], sequence_length=20) == []
