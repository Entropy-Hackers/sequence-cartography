"""The icon's spiral against spec/fixtures/spiral.json -- the editor's
roll (web/src/app/shared/spiral.spec.ts) checks the same file, so a
position sits at the same place on the Atlas icon and on the roll."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from seqcarto_video.icon import GEOMETRY, PIXELS_PER_UNIT, SIZE, downsized_strip, render_spiral, spiral_fraction, spiral_point

VECTORS = json.loads((Path(__file__).resolve().parents[3] / "spec" / "fixtures" / "spiral.json").read_text())
TOL = VECTORS["tolerance"]


def test_same_geometry_as_the_roll():
    assert VECTORS["geometry"] == GEOMETRY


@pytest.mark.parametrize("case", VECTORS["points"], ids=lambda c: f"t={c['t']}")
def test_point(case):
    x, y = spiral_point(case["t"])
    assert float(x) == pytest.approx(case["x"], abs=TOL)
    assert float(y) == pytest.approx(case["y"], abs=TOL)


@pytest.mark.parametrize("case", VECTORS["fractions"], ids=lambda c: c["name"])
def test_fraction(case):
    assert float(spiral_fraction(case["x"], case["y"])) == pytest.approx(case["t"], abs=TOL)


def test_vectorized_like_render_spiral():
    """render_spiral resolves every pixel at once: the array form gives the
    same as one point at a time."""
    xs = np.array([c["x"] for c in VECTORS["fractions"]])
    ys = np.array([c["y"] for c in VECTORS["fractions"]])
    np.testing.assert_allclose(spiral_fraction(xs, ys), [c["t"] for c in VECTORS["fractions"]], atol=TOL)


def _tiles(tmp_path, widths_and_values, height=60):
    paths = []
    for i, (width, bgr) in enumerate(widths_and_values):
        path = tmp_path / f"stripe_{i:05d}.png"
        cv2.imwrite(str(path), np.full((height, width, 3), bgr, dtype=np.uint8))
        paths.append(path)
    return paths


RED, GREEN = (0, 0, 255), (0, 255, 0)


def test_picture_has_its_content_where_the_editor_expects_it(tmp_path):
    """First 30 % red, the rest green: every point of the track shows the
    colour of its own time, off the track the picture is transparent."""
    picture = render_spiral(_tiles(tmp_path, [(900, RED), (1500, GREEN), (600, GREEN)]))
    assert picture.shape == (SIZE * PIXELS_PER_UNIT, SIZE * PIXELS_PER_UNIT, 4)
    for t in np.linspace(0.005, 0.995, 100):
        if abs(t - 0.3) < 0.005:
            continue
        x, y = spiral_point(t)
        b, g, r, alpha = picture[int(y * PIXELS_PER_UNIT), int(x * PIXELS_PER_UNIT)].astype(int)
        assert alpha == 255, t
        assert (r > 200 and g < 50) if t < 0.3 else (g > 200 and r < 50), t
    assert picture[0, 0, 3] == 0
    assert picture[SIZE * PIXELS_PER_UNIT // 2, SIZE * PIXELS_PER_UNIT // 2, 3] == 0


def test_top_of_the_frame_faces_outwards(tmp_path):
    tile = np.zeros((60, 3000, 3), dtype=np.uint8)
    tile[:30], tile[30:] = RED, GREEN
    cv2.imwrite(str(tmp_path / "s.png"), tile)
    picture = render_spiral([tmp_path / "s.png"])
    t = 0.2
    x, y = spiral_point(t)
    out = np.array([x - SIZE / 2, y - SIZE / 2]) / np.hypot(x - SIZE / 2, y - SIZE / 2)
    for sign, channel in ((1, 2), (-1, 1)):
        px, py = (np.array([x, y]) + sign * 4 * out) * PIXELS_PER_UNIT
        assert picture[int(py), int(px), channel] > 200


def test_strip_averages_instead_of_picking_single_frames(tmp_path):
    tile = np.zeros((10, 1000, 3), dtype=np.uint8)
    tile[:, ::2] = 255  # every other frame white
    cv2.imwrite(str(tmp_path / "s.png"), tile)
    strip = downsized_strip([tmp_path / "s.png"], 100, 4)
    assert abs(int(strip.mean()) - 127) <= 2 and strip.std() < 5


def test_no_readable_tiles(tmp_path):
    with pytest.raises(ValueError):
        render_spiral([tmp_path / "missing.jpg"])


def test_the_radius_stays_and_the_windings_grow_with_the_length():
    from seqcarto_video.icon import GEOMETRY, OUTER_RADIUS, geometry_for

    short, few, six, most = geometry_for(2), geometry_for(5), geometry_for(6), geometry_for(20)
    assert all(g["outerRadius"] == OUTER_RADIUS and g["by_length"] for g in (short, few, six, most))
    assert {k: six[k] for k in GEOMETRY} == GEOMETRY  # six windings: what every spiral had
    assert few["innerRadius"] == most["innerRadius"] == GEOMETRY["innerRadius"]  # from 5 on they fill the circle
    assert abs(few["band"] - 14 * 6 / 5) < 1e-3 and abs(most["band"] - 14 * 6 / 20) < 1e-3
    assert short["band"] == few["band"] and short["innerRadius"] > 70  # fewer: as far apart as 5, the middle empty


def test_a_picture_unwound_and_wound_again_keeps_its_strip():
    import numpy as np

    from seqcarto_video.icon import GEOMETRY, geometry_for, unwind, wind

    strip = np.zeros((24, 4000, 3), np.uint8)
    strip[:, :2000] = (0, 0, 255)  # first half red
    strip[:, 2000:] = (255, 0, 0)  # second half blue
    back = unwind(wind(strip, GEOMETRY), GEOMETRY)
    w = back.shape[1]
    assert back[12, int(w * 0.2), 2] > 200 and back[12, int(w * 0.8), 0] > 200
    again = unwind(wind(back, geometry_for(5)), geometry_for(5))
    assert again[12, int(again.shape[1] * 0.2), 2] > 200 and again[12, int(again.shape[1] * 0.8), 0] > 200
