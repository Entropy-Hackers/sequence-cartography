import json
from pathlib import Path

import pytest

from seqcarto_core import normalize_runs, utf16_length

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "spec" / "fixtures" / "runs-utf16.json").read_text())


def _canonical(runs):
    # json keeps true and 1 apart, which == on dicts does not
    return json.dumps(runs, sort_keys=True)


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda c: c["name"])
def test_shared_vector(case):
    """spec/fixtures/runs-utf16.json -- the editor's text-runs.spec.ts
    checks normalizeRuns against the same cases."""
    got = normalize_runs(case["runs"], utf16_length(case["title"]))
    assert _canonical(got) == _canonical(case["expect"])


def test_utf16_length_counts_like_the_browser():
    assert utf16_length("") == 0
    assert utf16_length("abc") == 3
    assert utf16_length("a\U0001F600b") == 4
    assert utf16_length("é") == 1


def test_normalize_does_not_touch_its_input():
    runs = [{"start": 0, "end": 2, "style": {"bold": True}}, {"start": 2, "end": 4, "style": {"bold": True}}]
    before = json.dumps(runs)
    assert normalize_runs(runs, 4) == [{"start": 0, "end": 4, "style": {"bold": True}}]
    assert json.dumps(runs) == before


def test_normalize_is_idempotent():
    for case in VECTORS["cases"]:
        length = utf16_length(case["title"])
        once = normalize_runs(case["runs"], length)
        assert _canonical(normalize_runs(once, length)) == _canonical(once)
