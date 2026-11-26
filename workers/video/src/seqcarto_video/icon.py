"""The spiral preview (Kreiskarte): one picture per source, the whole film
as one track -- its motion image (the slit-scan stripe tiles the analysis
already wrote), downsized and wound into a spiral. Computed once by the
worker; the Atlas card and the editor's roll only show it, and cut the
sequence's hierarchy into it as spaces in the track.

The track starts outside at the top, winds clockwise and ends in the
middle (asked for 2026-11-23; Bauprompt section 7 had it the other way
round). Position maps to the way along the track: r^2 falls linearly
with t, so equal times get equal lengths on every winding. Same mapping
as the editor (`web/src/app/shared/spiral.ts`), checked on both sides
against `spec/fixtures/spiral.json`.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

# In units of the SVG the web draws over the picture (its viewBox).
SIZE = 256
TURNS = 6
INNER_RADIUS = 16.0
OUTER_RADIUS = 118.0
BAND = 14.0  # the picture's height across the track; windings are 17 apart

# What a picture was rendered with. The web shows it only with the overlay
# drawn in the same geometry -- an older picture never sits under the wrong
# geometry. GEOMETRY is the one every spiral had until 2026-11-26: six
# windings whatever the length.
GEOMETRY = {"size": SIZE, "turns": TURNS, "innerRadius": INNER_RADIUS, "outerRadius": OUTER_RADIUS, "band": BAND}

PIXELS_PER_UNIT = 2  # 512 px: sharp at the roll's 240 css px on a 2x screen
SUPERSAMPLING = 2

_TWO_PI = 2 * np.pi
SPACING = (OUTER_RADIUS - INNER_RADIUS) / TURNS  # 17: between windings, as long as there is room


def geometry_for(length: int, per_turn: int) -> dict:
    """Always the same radius; the number of windings grows with the length
    (decided 2026-11-26, docs/konzept-sequenzarten.md). A short sequence
    has few, ending far outside; from six on the windings come closer, so
    that a long one fits into the same circle. Windings and band keep
    their proportion."""
    turns = max(0.05, length / per_turn)
    spacing = min(SPACING, (OUTER_RADIUS - INNER_RADIUS) / turns)
    return {
        "size": SIZE, "turns": round(turns, 4), "innerRadius": round(OUTER_RADIUS - spacing * turns, 4),
        "outerRadius": OUTER_RADIUS, "band": round(BAND * spacing / SPACING, 4), "by_length": True,
    }


def _g(g):
    g = g or GEOMETRY
    return g["turns"], g["innerRadius"], g["outerRadius"], g["band"], g["size"]


def spiral_point(t, g=None):
    """The track point at fraction `t` (0..1, scalar or array)."""
    turns, inner, outer, _, size = _g(g)
    t = np.asarray(t, dtype=np.float64)
    radius = np.sqrt(outer**2 - (outer**2 - inner**2) * t)
    angle = _TWO_PI * turns * (outer - radius) / (outer - inner)
    return size / 2 + radius * np.sin(angle), size / 2 - radius * np.cos(angle)


def _resolve(x, y, g=None):
    """For points: (wound, radius) -- `wound` is how far along all the
    windings the point's own winding is at its angle (0..1; beyond 1
    inside the track's end)."""
    turns, inner, outer, _, size = _g(g)
    dx = np.asarray(x, dtype=np.float64) - size / 2
    dy = np.asarray(y, dtype=np.float64) - size / 2
    radius = np.hypot(dx, dy)
    angle = np.mod(np.arctan2(dx, -dy), _TWO_PI) / _TWO_PI
    from_radius = (outer - radius) / (outer - inner)
    # half up, as JavaScript's Math.round -- np.round goes to even
    k = np.clip(np.floor(from_radius * turns - angle + 0.5), 0, np.ceil(turns))
    return (angle + k) / turns, radius


def _fraction_at(wound, g=None):
    _, inner, outer, _, _ = _g(g)
    radius = outer - (outer - inner) * np.clip(wound, 0.0, 1.0)
    return (outer**2 - radius**2) / (outer**2 - inner**2)


def spiral_fraction(x, y, g=None):
    """The track fraction (0..1) a point belongs to (scalar or array): at
    the point's angle, the winding whose radius is closest. The inverse of
    `spiral_point` on the track."""
    return _fraction_at(_resolve(x, y, g)[0], g)


def track_length(g=None) -> float:
    turns, inner, outer, _, _ = _g(g)
    return np.pi * turns * (outer + inner)


def downsized_strip(stripe_tile_paths: list[Path], width: int, height: int) -> np.ndarray:
    """The whole motion image `width` x `height`. Every tile is averaged
    down on its own (a long film's is hundreds of thousands of columns
    wide), to the place its frames have in the whole."""
    tiles = [t for t in (cv2.imread(str(p)) for p in stripe_tile_paths) if t is not None]
    if not tiles:
        raise ValueError("no readable stripe tiles to build a spiral from")
    edges = np.cumsum([0] + [t.shape[1] for t in tiles])
    places = np.round(edges / edges[-1] * width).astype(int)
    strip = np.zeros((height, width, 3), dtype=np.uint8)
    for tile, x0, x1 in zip(tiles, places[:-1], places[1:], strict=True):
        if x1 > x0:
            # averaged across first, then along: INTER_AREA only averages
            # in a direction it shrinks
            across = cv2.resize(tile, (tile.shape[1], height), interpolation=cv2.INTER_AREA)
            along = cv2.INTER_AREA if x1 - x0 <= tile.shape[1] else cv2.INTER_LINEAR
            strip[:, x0:x1] = cv2.resize(across, (int(x1 - x0), height), interpolation=along)
    return strip


def render_spiral(stripe_tile_paths: list[Path], g=None) -> np.ndarray:
    """A square BGRA picture: the motion image along the track, transparent
    between the windings, the top of the film's frames facing outwards."""
    _, _, _, band, _ = _g(g)
    scale = PIXELS_PER_UNIT * SUPERSAMPLING
    strip = downsized_strip(stripe_tile_paths, round(track_length(g) * scale), max(2, round(band * scale)))
    return wind(strip, g)


def wind(strip: np.ndarray, g=None) -> np.ndarray:
    """The strip (BGR, the whole sequence from left to right) wound along
    the track of geometry `g`."""
    _, inner, outer, band, size = _g(g)
    scale = PIXELS_PER_UNIT * SUPERSAMPLING
    pixels = size * scale
    height, width = strip.shape[:2]
    yy, xx = (np.mgrid[0:pixels, 0:pixels] + 0.5) / scale
    wound, radius = _resolve(xx, yy, g)
    outwards = radius - (outer - (outer - inner) * wound)
    map_x = (_fraction_at(wound, g) * width - 0.5).astype(np.float32)
    map_y = ((0.5 - outwards / band) * height - 0.5).astype(np.float32)
    picture = cv2.remap(strip, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    on_track = ((np.abs(outwards) <= band / 2) & (wound <= 1)).astype(np.float32)

    # shrink with premultiplied alpha, so the edges don't darken
    small = size * PIXELS_PER_UNIT
    alpha = cv2.resize(on_track, (small, small), interpolation=cv2.INTER_AREA)
    color = cv2.resize(picture.astype(np.float32) * on_track[..., None], (small, small), interpolation=cv2.INTER_AREA)
    color /= np.maximum(alpha, 1e-6)[..., None]
    return np.dstack([color, alpha * 255]).round().clip(0, 255).astype(np.uint8)


def unwind(picture: np.ndarray, g=None, height: int = 24) -> np.ndarray:
    """The strip back from a spiral picture (BGR or BGRA) of geometry `g`:
    for sequences whose own strip was not kept, to wind them anew."""
    _, _, _, band, size = _g(g)
    scale = picture.shape[0] / size
    width = int(round(track_length(g) * PIXELS_PER_UNIT))
    t = (np.arange(width) + 0.5) / width
    across = (np.arange(height) + 0.5) / height - 0.5  # -0.5 outside .. 0.5 inside
    x0, y0 = spiral_point(t, g)
    cx = cy = size / 2
    r = np.hypot(x0 - cx, y0 - cy)
    ux, uy = (x0 - cx) / r, (y0 - cy) / r
    xs = (x0[None, :] - across[:, None] * band * ux[None, :]) * scale - 0.5
    ys = (y0[None, :] - across[:, None] * band * uy[None, :]) * scale - 0.5
    return cv2.remap(picture[..., :3], xs.astype(np.float32), ys.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def write_spiral(stripe_tile_paths: list[Path], out_path: Path, g=None) -> Path:
    return write_picture(render_spiral(stripe_tile_paths, g), out_path)


def write_picture(picture: np.ndarray, out_path: Path) -> Path:
    ok, data = cv2.imencode(out_path.suffix, picture, [cv2.IMWRITE_WEBP_QUALITY, 88])
    if not ok:
        raise ValueError(f"could not encode {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f"{out_path.name}.tmp")
    tmp.write_bytes(data.tobytes())
    tmp.replace(out_path)
    return out_path
