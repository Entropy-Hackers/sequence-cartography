"""Layouts of N elements in a plane, and the adjacency graph each induces.

A layout is an integer array pos[i] = (row, column) on a square grid, or an
array of points for free layouts (adjacency = Voronoi cells that share a side
not longer than a bound). Everything is deterministic."""
import numpy as np
from scipy.spatial import Voronoi


def raster(n, b):
    i = np.arange(n)
    return np.c_[i // b, i % b]


def serpentine(n, b):
    p = raster(n, b)
    odd = p[:, 0] % 2 == 1
    p[odd, 1] = b - 1 - p[odd, 1]
    return p


def hilbert(order):
    n = 4 ** order
    out = np.zeros((n, 2), int)
    for d in range(n):
        x = y = 0
        t, s = d, 1
        while s < 2 ** order:
            rx = 1 & (t // 2)
            ry = 1 & (t ^ rx)
            if ry == 0:
                if rx == 1:
                    x, y = s - 1 - x, s - 1 - y
                x, y = y, x
            x += s * rx
            y += s * ry
            t //= 4
            s *= 2
        out[d] = y, x
    return out


def morton(order):
    n = 4 ** order
    i = np.arange(n)
    r = np.zeros(n, int)
    c = np.zeros(n, int)
    for k in range(order):
        c |= ((i >> (2 * k)) & 1) << k
        r |= ((i >> (2 * k + 1)) & 1) << k
    return np.c_[r, c]


def grid_spiral(a, b):
    """Clockwise, from the outside to the middle, on an a x b grid."""
    out, top, bot, left, right = [], 0, a - 1, 0, b - 1
    while top <= bot and left <= right:
        out += [(top, c) for c in range(left, right + 1)]
        out += [(r, right) for r in range(top + 1, bot + 1)]
        if top < bot:
            out += [(bot, c) for c in range(right - 1, left - 1, -1)]
        if left < right:
            out += [(r, left) for r in range(bot - 1, top, -1)]
        top, bot, left, right = top + 1, bot - 1, left + 1, right - 1
    return np.array(out)


def lines(lengths):
    """One line per segment (semantic line breaks), left-aligned."""
    out = []
    for r, l in enumerate(lengths):
        out += [(r, c) for c in range(l)]
    return np.array(out)


def spiral_equal_arc(n, turns=None):
    """Archimedean, equal arc length per element; by default with cells
    about as long as the windings are apart (the demonstrator winds by the
    sequence's length instead, 5 to 20 times: pass `turns`)."""
    turns = turns or np.sqrt(n / np.pi) * .98
    th = np.linspace(0, 2 * np.pi * turns, 200000)
    r = th / (2 * np.pi)
    s = np.r_[0, np.cumsum(np.hypot(np.diff(r * np.cos(th)), np.diff(r * np.sin(th))))]
    t = np.interp((np.arange(n) + .5) / n * s[-1], s, th)
    rr = t / (2 * np.pi)
    return np.c_[rr * np.cos(t), rr * np.sin(t)]


def grid_edges(pos):
    at = {tuple(p): i for i, p in enumerate(pos.tolist())}
    e = set()
    for (r, c), i in at.items():
        for q in ((r + 1, c), (r, c + 1)):
            if q in at:
                e.add((min(i, at[q]), max(i, at[q])))
    return e


def helical_edges(n, p):
    """Equal angle, p elements per winding: i beside i+1 and i+p."""
    return {(i, i + 1) for i in range(n - 1)} | {(i, i + p) for i in range(n - p)}


def voronoi_edges(pts, bound=1.75):
    v = Voronoi(pts)
    d = np.linalg.norm(pts[v.ridge_points[:, 0]] - pts[v.ridge_points[:, 1]], axis=1)
    keep = d < bound * np.median(d)
    return {(int(min(a, b)), int(max(a, b))) for a, b in v.ridge_points[keep]}


def betti(n, e):
    """(components, independent cycles) of the graph."""
    parent = list(range(n))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    comp = n
    for a, b in e:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
            comp -= 1
    return comp, len(e) - n + comp


def measure(n, e, related=None):
    """t tears, f non-sequential adjacencies, u of them related, s spurious."""
    path = {(i, i + 1) for i in range(n - 1)}
    t, false = len(path - e), e - path
    b0, b1 = betti(n, e)
    lag = np.array([b - a for a, b in false]) if false else np.array([0])
    u = sum(related(a, b) for a, b in false) if related else 0
    return {"n": n, "edges": len(e), "beta0": b0, "beta1": b1, "t": t, "f": len(false), "u": u, "s": len(false) - u,
            "check": len(false) == b1 - (b0 - 1) + t, "mean_lag": float(lag.mean()), "median_lag": float(np.median(lag)), "max_lag": int(lag.max()),
            "odd_lags": float((lag % 2 == 1).mean())}
