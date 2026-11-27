from types import SimpleNamespace

import pytest

from seqcarto_api.rules import (
    LEVEL_NAME_MAX,
    effective_outline_level,
    merge_level_names,
    merge_page,
    parse_runs,
    parse_style_patch,
)


@pytest.mark.parametrize(
    ("current", "changes", "expected"),
    [
        ({}, {"format": "A5"}, {"format": "A5"}),
        ({"format": "A5", "marginTop": 10}, {"marginTop": 0}, {"format": "A5", "marginTop": 0}),
        ({"format": "A5"}, {"format": None}, {}),
        ({}, {"format": None}, {}),
        (None, {"orientation": "landscape"}, {"orientation": "landscape"}),
        ({"marginLeft": 5}, {}, {"marginLeft": 5}),
        ({}, {"marginRight": 100, "marginLeft": 12.5}, {"marginRight": 100, "marginLeft": 12.5}),
        ({"tocDepth": 2}, {"tocDepth": 3}, {"tocDepth": 3}),
    ],
)
def test_merge_page(current, changes, expected):
    before = dict(current or {})
    assert merge_page(current, changes) == (expected, None)
    assert (current or {}) == before  # never in place: the stored JSON would not notice


@pytest.mark.parametrize(
    "changes",
    ["A4", [], None, {"format": "A0"}, {"format": ["A4"][0] + " "}, {"orientation": "upside down"}, {"marginTop": -1},
     {"marginTop": 101}, {"marginTop": "10"}, {"marginTop": True}, {"marginTop": float("nan")}, {"colour": "red"},
     {"format": ["A4"]}, {"orientation": {}}, {"tocDepth": 0}, {"tocDepth": 7}, {"tocDepth": 2.5}, {"tocDepth": True}],
)
def test_merge_page_refuses(changes):
    page, error = merge_page({"format": "A4"}, changes)
    assert page is None and error


@pytest.mark.parametrize(
    ("current", "changes", "expected"),
    [
        ({}, {"1": "Akt", "2": "Szene"}, {"1": "Akt", "2": "Szene"}),
        ({"1": "Akt"}, {"1": " Teil "}, {"1": "Teil"}),
        ({"1": "Akt"}, {"1": None}, {}),
        ({"1": "Akt"}, {"1": "  "}, {}),
        (None, {"9": "x" * LEVEL_NAME_MAX}, {"9": "x" * LEVEL_NAME_MAX}),
    ],
)
def test_merge_level_names(current, changes, expected):
    assert merge_level_names(current, changes) == (expected, None)


@pytest.mark.parametrize("changes", [None, [], {"0": "x"}, {"10": "x"}, {"a": "x"}, {"": "x"}, {"1": 5}, {"1": "x" * 65}, {"²": "x"}])
def test_merge_level_names_refuses(changes):
    names, error = merge_level_names({"1": "Akt"}, changes)
    assert names is None and error


def _tag(level=1, style=None, style_id=None):
    return SimpleNamespace(level=level, style=style, style_id=style_id)


STYLES = {"h2": SimpleNamespace(attributes={"outlineLevel": 2}), "text": SimpleNamespace(attributes={}), "none": SimpleNamespace(attributes=None)}


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        (_tag(), None),
        (_tag(style_id="h2"), 2),
        (_tag(style={"outlineLevel": 1}, style_id="h2"), 1),
        (_tag(style={"outlineLevel": 0}, style_id="h2"), None),  # body text on purpose
        (_tag(style={"outlineLevel": None}, style_id="h2"), None),
        (_tag(style={"bold": True}, style_id="h2"), 2),
        (_tag(style_id="text"), None),
        (_tag(style_id="none"), None),
        (_tag(style_id="deleted"), None),
        (_tag(level=2, style={"outlineLevel": 1}), None),  # text between clips is never a heading
    ],
)
def test_effective_outline_level(tag, expected):
    assert effective_outline_level(tag, STYLES) == expected


def test_parse_style_patch():
    assert parse_style_patch({"bold": True, "size": None, "indent": 0}) == ({"bold": True, "indent": 0}, None)
    for bad in (None, [], "bold"):
        assert parse_style_patch(bad)[0] is None and parse_style_patch(bad)[1]


@pytest.mark.parametrize(
    "value",
    ["bold", None, {}, ["x"], [{"start": 0, "end": 1}], [{"start": 0, "end": 1, "style": []}],
     [{"end": 1, "style": {}}], [{"start": "a", "end": 1, "style": {}}], [{"start": None, "end": 1, "style": {}}],
     [{"start": float("inf"), "end": 1, "style": {}}]],
)
def test_parse_runs_refuses(value):
    runs, error = parse_runs(value, "Text")
    assert runs is None and error


def test_parse_runs_clamps_in_utf16_units():
    # what is accepted is checked against spec/fixtures/runs-utf16.json in core
    assert parse_runs([{"start": 1, "end": 9, "style": {"bold": True}}], "a\U0001F600") == ([{"start": 1, "end": 3, "style": {"bold": True}}], None)
