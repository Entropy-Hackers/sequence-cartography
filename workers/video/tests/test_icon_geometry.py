"""The icon's spiral against spec/fixtures/spiral.json -- the editor's
roll (web/src/app/shared/spiral.spec.ts) checks the same file, so a
position sits at the same place on the Atlas icon and on the roll."""

import json
from pathlib import Path

import numpy as np
import pytest

from seqcarto_video.icon import CANVAS_SIZE, INNER_RADIUS, MAX_RADIUS, TURNS, spiral_fraction, spiral_point

VECTORS = json.loads((Path(__file__).resolve().parents[3] / "spec" / "fixtures" / "spiral.json").read_text())
TOL = VECTORS["tolerance"]


def test_same_geometry_as_the_roll():
    assert VECTORS["geometry"] == {"size": CANVAS_SIZE, "turns": TURNS, "innerRadius": INNER_RADIUS, "maxRadius": MAX_RADIUS}


@pytest.mark.parametrize("case", VECTORS["points"], ids=lambda c: f"t={c['t']}")
def test_point(case):
    x, y = spiral_point(case["t"])
    assert float(x) == pytest.approx(case["x"], abs=TOL)
    assert float(y) == pytest.approx(case["y"], abs=TOL)


@pytest.mark.parametrize("case", VECTORS["fractions"], ids=lambda c: c["name"])
def test_fraction(case):
    assert float(spiral_fraction(case["x"], case["y"])) == pytest.approx(case["t"], abs=TOL)


def test_vectorized_like_render_icon():
    """render_icon resolves every pixel at once: the array form gives the
    same as one point at a time."""
    xs = np.array([c["x"] for c in VECTORS["fractions"]])
    ys = np.array([c["y"] for c in VECTORS["fractions"]])
    np.testing.assert_allclose(spiral_fraction(xs, ys), [c["t"] for c in VECTORS["fractions"]], atol=TOL)
