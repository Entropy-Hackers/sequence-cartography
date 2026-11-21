"""Formatting of parts of a text ("runs"): character ranges [start, end)
with their own attributes, on top of the paragraph's look.

Offsets count UTF-16 code units, as the browser's strings do -- an emoji
outside the Basic Multilingual Plane is two units there and one
character in Python. The normalized form is the editor's
(`web/.../text-runs.ts::normalizeRuns`): sorted, non-overlapping,
non-empty, inside the text, no null values, and never two touching
neighbours with the same look. Both sides are checked against the same
vectors in `spec/fixtures/runs-utf16.json`.
"""

from __future__ import annotations


def utf16_length(text: str) -> int:
    """The text's length as the browser counts it."""
    return len(text.encode("utf-16-le")) // 2


def _same_value(a, b) -> bool:
    # JavaScript's ===: true and 1 differ, 1 and 1.0 do not.
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


def _same_style(a: dict, b: dict) -> bool:
    return a.keys() == b.keys() and all(_same_value(a[k], b[k]) for k in a)


def normalize_runs(runs: list[dict], length: int) -> list[dict]:
    """Runs in normalized form for a text of `length` UTF-16 units. Where
    runs overlap, the one starting first (in input order on a tie) wins."""
    out: list[dict] = []
    for run in sorted(runs, key=lambda r: r["start"]):
        start = max(0, run["start"], out[-1]["end"] if out else 0)
        end = min(length, run["end"])
        style = {k: v for k, v in run["style"].items() if v is not None}
        if start >= end or not style:
            continue
        if out and out[-1]["end"] == start and _same_style(out[-1]["style"], style):
            out[-1]["end"] = end
        else:
            out.append({"start": start, "end": end, "style": style})
    return out
