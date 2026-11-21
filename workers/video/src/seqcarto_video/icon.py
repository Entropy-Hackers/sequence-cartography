"""The Atlas icon: one small, padded spiral render per source, built by
warping the already-written stripe tiles (the same slit-scan data the
sequence itself is built from) onto an Archimedean spiral.

Ported from the frontend prototype (`web/src/app/shared/spiral-card/
spiral-image-render.ts::renderImageSpiral`, geometry from `spiral-math.ts`)
into plain numpy/cv2 -- same inverse mapping, computed once per source
instead of live per Atlas card, and with a much smaller `MAX_RADIUS`
relative to the canvas so it reads as a padded thumbnail, not edge to edge.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

CANVAS_SIZE = 256
TURNS = 8
INNER_RADIUS = 10.0
MAX_RADIUS = 110.0
HALF_WIDTH = 14.0


def spiral_point(
    t,
    size: int = CANVAS_SIZE,
    turns: float = TURNS,
    inner_radius: float = INNER_RADIUS,
    max_radius: float = MAX_RADIUS,
):
    """The track point at fraction `t` (0..1, scalar or array): starts at
    the top of the centre, winds clockwise outwards. Same mapping as the
    editor's roll (`web/src/app/shared/spiral.ts::spiralPoint`)."""
    center = size / 2.0
    radius = inner_radius + (max_radius - inner_radius) * np.asarray(t, dtype=np.float64)
    angle = 2 * np.pi * turns * np.asarray(t, dtype=np.float64)
    return center + radius * np.sin(angle), center - radius * np.cos(angle)


def spiral_fraction(
    x,
    y,
    size: int = CANVAS_SIZE,
    turns: float = TURNS,
    inner_radius: float = INNER_RADIUS,
    max_radius: float = MAX_RADIUS,
):
    """The track fraction (0..1) a point belongs to (scalar or array): at
    the point's angle, the winding whose radius is closest. The inverse
    of `spiral_point` on the track; checked against the editor's
    `spiralFraction` via `spec/fixtures/spiral.json`."""
    two_pi = 2 * np.pi
    center = size / 2.0
    dx = np.asarray(x, dtype=np.float64) - center
    dy = np.asarray(y, dtype=np.float64) - center
    radius = np.hypot(dx, dy)
    norm_angle = np.mod(np.arctan2(dy, dx) + np.pi / 2, two_pi)
    t_from_radius = np.clip((radius - inner_radius) / (max_radius - inner_radius), 0.0, 1.0)
    k = np.maximum(0.0, np.round(t_from_radius * turns - norm_angle / two_pi))
    return np.clip((norm_angle / two_pi + k) / turns, 0.0, 1.0)


def _load_atlas(stripe_tile_paths: list[Path]) -> np.ndarray:
    """Concatenates every stripe tile (already time-ordered) into one wide
    BGR array -- the full slit-scan timeline for the whole source, same as
    `loadStripeAtlas` did for the live canvas version."""
    tiles = [cv2.imread(str(p)) for p in stripe_tile_paths]
    tiles = [t for t in tiles if t is not None]
    if not tiles:
        raise ValueError("no readable stripe tiles to build an icon from")
    height = tiles[0].shape[0]
    tiles = [t if t.shape[0] == height else cv2.resize(t, (t.shape[1], height)) for t in tiles]
    return np.concatenate(tiles, axis=1)


def render_icon(
    stripe_tile_paths: list[Path],
    size: int = CANVAS_SIZE,
    turns: float = TURNS,
    inner_radius: float = INNER_RADIUS,
    max_radius: float = MAX_RADIUS,
    half_width: float = HALF_WIDTH,
) -> np.ndarray:
    """Returns a `size x size` BGRA array: the spiral, transparent outside
    the band and the gaps between windings. Vectorized over every
    destination pixel at once rather than a per-pixel Python loop --
    the per-pixel polar math is identical to `renderImageSpiral`."""
    atlas = _load_atlas(stripe_tile_paths)
    src_h, src_w = atlas.shape[:2]

    center = size / 2.0
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
    radius = np.hypot(xx - center, yy - center)
    t = spiral_fraction(xx, yy, size, turns, inner_radius, max_radius)

    ideal_radius = inner_radius + (max_radius - inner_radius) * t
    offset = radius - ideal_radius

    in_band = (radius >= inner_radius - 2) & (radius <= max_radius + 2) & (np.abs(offset) <= half_width)

    row_frac = np.clip(offset / half_width / 2 + 0.5, 0.0, 1.0)
    row = np.clip(np.round(row_frac * (src_h - 1)), 0, src_h - 1).astype(np.intp)
    col = np.clip(np.round(t * (src_w - 1)), 0, src_w - 1).astype(np.intp)

    out = np.zeros((size, size, 4), dtype=np.uint8)
    sampled = atlas[row, col]  # BGR, shape (size, size, 3), safe even where in_band is False
    out[..., :3] = sampled
    out[..., 3] = np.where(in_band, 255, 0).astype(np.uint8)
    return out


def write_icon(stripe_tile_paths: list[Path], out_path: Path, **kwargs) -> Path:
    icon = render_icon(stripe_tile_paths, **kwargs)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), icon)
    return out_path
