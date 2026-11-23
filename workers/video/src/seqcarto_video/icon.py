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

# What a picture was rendered with. The web shows it only if this is what
# it draws its overlay with -- an older picture never sits under the wrong
# geometry.
GEOMETRY = {"size": SIZE, "turns": TURNS, "innerRadius": INNER_RADIUS, "outerRadius": OUTER_RADIUS, "band": BAND}

PIXELS_PER_UNIT = 2  # 512 px: sharp at the roll's 240 css px on a 2x screen
SUPERSAMPLING = 2

_TWO_PI = 2 * np.pi


def spiral_point(t):
    """The track point at fraction `t` (0..1, scalar or array)."""
    t = np.asarray(t, dtype=np.float64)
    radius = np.sqrt(OUTER_RADIUS**2 - (OUTER_RADIUS**2 - INNER_RADIUS**2) * t)
    angle = _TWO_PI * TURNS * (OUTER_RADIUS - radius) / (OUTER_RADIUS - INNER_RADIUS)
    return SIZE / 2 + radius * np.sin(angle), SIZE / 2 - radius * np.cos(angle)


def _resolve(x, y):
    """For points: (wound, radius) -- `wound` is how far along all the
    windings the point's own winding is at its angle (0..1; beyond 1
    inside the track's end)."""
    dx = np.asarray(x, dtype=np.float64) - SIZE / 2
    dy = np.asarray(y, dtype=np.float64) - SIZE / 2
    radius = np.hypot(dx, dy)
    angle = np.mod(np.arctan2(dx, -dy), _TWO_PI) / _TWO_PI
    from_radius = (OUTER_RADIUS - radius) / (OUTER_RADIUS - INNER_RADIUS)
    # half up, as JavaScript's Math.round -- np.round goes to even
    k = np.clip(np.floor(from_radius * TURNS - angle + 0.5), 0, TURNS)
    return (angle + k) / TURNS, radius


def _fraction_at(wound):
    radius = OUTER_RADIUS - (OUTER_RADIUS - INNER_RADIUS) * np.clip(wound, 0.0, 1.0)
    return (OUTER_RADIUS**2 - radius**2) / (OUTER_RADIUS**2 - INNER_RADIUS**2)


def spiral_fraction(x, y):
    """The track fraction (0..1) a point belongs to (scalar or array): at
    the point's angle, the winding whose radius is closest. The inverse of
    `spiral_point` on the track."""
    return _fraction_at(_resolve(x, y)[0])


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


def render_spiral(stripe_tile_paths: list[Path]) -> np.ndarray:
    """A square BGRA picture: the motion image along the track, transparent
    between the windings, the top of the film's frames facing outwards."""
    scale = PIXELS_PER_UNIT * SUPERSAMPLING
    pixels = SIZE * scale
    track = np.pi * TURNS * (OUTER_RADIUS + INNER_RADIUS)  # its length, in units
    strip = downsized_strip(stripe_tile_paths, round(track * scale), round(BAND * scale))
    height, width = strip.shape[:2]

    yy, xx = (np.mgrid[0:pixels, 0:pixels] + 0.5) / scale
    wound, radius = _resolve(xx, yy)
    outwards = radius - (OUTER_RADIUS - (OUTER_RADIUS - INNER_RADIUS) * wound)
    map_x = (_fraction_at(wound) * width - 0.5).astype(np.float32)
    map_y = ((0.5 - outwards / BAND) * height - 0.5).astype(np.float32)
    picture = cv2.remap(strip, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    on_track = ((np.abs(outwards) <= BAND / 2) & (wound <= 1)).astype(np.float32)

    # shrink with premultiplied alpha, so the edges don't darken
    small = SIZE * PIXELS_PER_UNIT
    alpha = cv2.resize(on_track, (small, small), interpolation=cv2.INTER_AREA)
    color = cv2.resize(picture.astype(np.float32) * on_track[..., None], (small, small), interpolation=cv2.INTER_AREA)
    color /= np.maximum(alpha, 1e-6)[..., None]
    return np.dstack([color, alpha * 255]).round().clip(0, 255).astype(np.uint8)


def write_spiral(stripe_tile_paths: list[Path], out_path: Path) -> Path:
    ok, data = cv2.imencode(out_path.suffix, render_spiral(stripe_tile_paths), [cv2.IMWRITE_WEBP_QUALITY, 88])
    if not ok:
        raise ValueError(f"could not encode {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f"{out_path.name}.tmp")
    tmp.write_bytes(data.tobytes())
    tmp.replace(out_path)
    return out_path
