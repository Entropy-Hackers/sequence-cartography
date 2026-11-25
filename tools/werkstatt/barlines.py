"""Where every bar of a known number of bars is in a recording.

A score says how many bars there are and in which metre; what is heard says
where something begins. One path for all bars: near heard downbeats, beats
and attacks, at a tempo that changes smoothly.
"""

from __future__ import annotations

import numpy as np
from numba import njit
from scipy.ndimage import gaussian_filter1d

DT = 0.02


@njit(cache=True)
def _path(gain, lo, hi, expect, stiff):
    """Frames of bars 0..n: bar i within lo[i]..hi[i], lengths near expect."""
    n = len(lo)
    width = 0
    for i in range(n):
        width = max(width, hi[i] - lo[i] + 1)
    S = np.full((n, width), -1e18)
    B = np.zeros((n, width), np.int32)
    for t in range(lo[0], hi[0] + 1):
        S[0, t - lo[0]] = gain[t]
    for i in range(1, n):
        a, b = max(1, int(.6 * expect[i - 1])), int(1.6 * expect[i - 1]) + 1
        for t in range(lo[i], hi[i] + 1):
            best, arg = -1e18, 0
            for d in range(a, b + 1):
                p = t - d
                if p < lo[i - 1] or p > hi[i - 1]:
                    continue
                l = np.log(d / expect[i - 1])
                v = S[i - 1, p - lo[i - 1]] - stiff * l * l
                if v > best:
                    best, arg = v, p
            S[i, t - lo[i]] = best + gain[t]
            B[i, t - lo[i]] = arg
    out = np.zeros(n, np.int64)
    out[-1] = lo[-1] + np.argmax(S[-1, :hi[-1] - lo[-1] + 1])
    for i in range(n - 1, 0, -1):
        out[i - 1] = B[i, out[i] - lo[i]]
    return out


def strength(rise, fps, beats, downs, duration):
    """How much speaks for a bar line, every DT."""
    t = np.arange(0, duration + DT, DT)
    e = np.maximum(0, rise - gaussian_filter1d(rise, .3 * fps))
    e = e / (gaussian_filter1d(e, 3 * fps) * 4 + .2 * e.mean() + 1e-9)
    g = .5 * np.minimum(1.2, np.interp(t, np.arange(len(e)) / fps, e))
    for times, weight in ((beats, .35), (downs, .9)):
        for x in times:
            i = int(round(x / DT))
            for k in range(-5, 6):
                if 0 <= i + k < len(g):
                    g[i + k] = max(g[i + k], 0) + weight * np.exp(-(k / 2.5) ** 2)
    return g


def guess(weights, t, bpm, start, end, marks=()):
    """Bar lines to begin with: as many beats in a bar as it weighs, at the
    tempo heard; through the known places `marks` (bar index, s)."""
    ok = ~np.isnan(bpm)
    grid = np.arange(start, end + .05, .05)
    v = np.exp(gaussian_filter1d(np.log(np.interp(grid, t[ok], bpm[ok])), 20))
    beat = np.r_[0, np.cumsum((v[1:] + v[:-1]) / 2 * .05 / 60)]
    q = np.r_[0, np.cumsum(weights)]
    fixed = [(0, start), *[m for m in marks if 0 < m[0] < len(weights)], (len(weights), end)]
    out = np.zeros(len(q))
    for (i, a), (j, b) in zip(fixed[:-1], fixed[1:]):
        ba, bb = np.interp([a, b], grid, beat)
        out[i:j + 1] = np.interp(ba + (q[i:j + 1] - q[i]) / (q[j] - q[i]) * (bb - ba), beat, grid)
    return out


def fit(weights, rise, fps, beats, downs, duration, t, bpm, start, end, marks=()):
    """Start of every bar and the end of the last (s). `bpm` is sometimes
    wrong: an even tempo is tried as well."""
    g = strength(rise, fps, beats, downs, duration)
    w = np.asarray(weights, float)
    frames = np.arange(len(g)) * DT
    best = None
    for curve in (bpm, np.full(len(t), 60.0)):
        x = guess(w, t, curve, start, end, marks)
        for wide, stiff, smooth in ((.3, 30.0, 5.0), (.28, 40.0, 3.0), (.25, 45.0, 2.0)):
            bar = np.diff(x)
            near = np.r_[bar, bar[-1]]
            expect = np.exp(gaussian_filter1d(np.log(np.maximum(bar, .05) / w), smooth, mode="nearest")) * w / DT
            edge = len(g) - 1
            lo, hi = np.clip(((x - wide * near) / DT).astype(np.int64), 0, edge), np.clip(((x + wide * near) / DT).astype(np.int64), 0, edge)
            lo[0], hi[0] = max(0, int((start - .3) / DT)), int((start + .3) / DT)
            lo[-1], hi[-1] = max(lo[-1], int((end - .5 * bar[-1]) / DT)), min(edge, int((end + .5 * bar[-1]) / DT))
            lo, hi = np.maximum.accumulate(lo), np.maximum.accumulate(hi)
            x = _path(g, lo, hi, expect, stiff) * DT
        bar = np.log(np.maximum(np.diff(x), .02) / w)
        score = float(np.mean(np.interp(x, frames, g))) - 4 * float(np.mean(np.diff(bar) ** 2))
        if best is None or score > best[0]:
            best = (score, x)
    return best[1]
