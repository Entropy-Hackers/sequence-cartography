"""Drawing for the workshop (Werkstatt): colours, canvas, spiral, and one
word picture per kind of data. `export.py` puts whole sequences together.

Every word picture has the three bands of an OM image, so the app can
switch them on and off: KEY (what one looks at), GLYPH (small pictures),
STRIP (everything, one column per moment -- the slit scan).
"""

from __future__ import annotations

import importlib.util
import math
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("icon", REPO / "workers/video/src/seqcarto_video/icon.py")
icon = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(icon)


def rgb(hexa: str) -> np.ndarray:
    return np.array([int(hexa[i:i + 2], 16) for i in (1, 3, 5)], float)
PAPER, INK, MUTED = rgb("#fbf8f3"), rgb("#1c1917"), rgb("#78716c")
GRID = rgb("#e3ddd3")
TRACK = rgb("#f0eae0")  # under a sparse strip, so the spaces in it show
BLUE, ORANGE, AQUA, WINE = rgb("#2a78d6"), rgb("#eb6834"), rgb("#1baf7a"), rgb("#a8326e")
KEY, GLYPH, STRIP = 150, 60, 46
HEIGHT = KEY + GLYPH + STRIP
SS = 2


def heat(v, color=INK, paper=PAPER):
    v = np.clip(np.nan_to_num(v), 0, 1)[..., None]
    return paper * (1 - v) + color * v


def diverging(v):
    """-1 blue .. 0 paper .. 1 orange"""
    v = np.nan_to_num(v)
    return np.where((v >= 0)[..., None], heat(v, ORANGE), heat(-v, BLUE))


def fit(img, w, h):
    """Averaged where it shrinks, as a slit scan is scaled down."""
    img = np.asarray(img, np.float32)
    for target, axis in ((h, 0), (w, 1)):
        size = img.shape[axis]
        shape = (img.shape[1], target) if axis == 0 else (target, img.shape[0])
        img = cv2.resize(img, shape, interpolation=cv2.INTER_AREA if target < size else cv2.INTER_NEAREST)
    return img


class Canvas:
    def __init__(self, w, h=HEIGHT):
        self.w, self.h = max(2, int(round(w))), h
        self.a = np.empty((h * SS, self.w * SS, 3), np.uint8)
        self.a[:] = PAPER.astype(np.uint8)

    def _p(self, pts):
        return np.round(np.asarray(pts, float) * SS * 16).astype(np.int32)

    def line(self, pts, color=INK, width=1.0):
        pts = np.asarray(pts, float)
        if len(pts) > 1:
            cv2.polylines(self.a, [self._p(pts)], False, tuple(map(int, color)), max(1, round(width * SS)), cv2.LINE_AA, 4)

    def poly(self, pts, color):
        cv2.fillPoly(self.a, [self._p(pts)], tuple(map(int, color)), cv2.LINE_AA, 4)

    def dot(self, x, y, r, color=INK):
        cv2.circle(self.a, tuple(self._p([x, y])), int(r * SS * 16), tuple(map(int, color)), -1, cv2.LINE_AA, 4)

    def ring(self, x, y, r, color=GRID, width=1):
        cv2.circle(self.a, tuple(self._p([x, y])), int(r * SS * 16), tuple(map(int, color)), max(1, round(width * SS)), cv2.LINE_AA, 4)

    def image(self, img, x, y, w, h):
        x0, x1 = round(x * SS), min(self.a.shape[1], round((x + w) * SS))
        y0, y1 = round(y * SS), round((y + h) * SS)
        if x1 > x0:
            self.a[y0:y1, x0:x1] = np.clip(fit(img, x1 - x0, y1 - y0), 0, 255).astype(np.uint8)

    def out(self):
        return cv2.resize(self.a, (self.w, self.h), interpolation=cv2.INTER_AREA)
_FONTS = Path(__import__("matplotlib").get_data_path()) / "fonts/ttf"


def font(size, bold=False):
    return ImageFont.truetype(str(_FONTS / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)


def text_on(img, x, y, text, size, color=INK, bold=False, anchor="la"):
    im = Image.fromarray(img)
    ImageDraw.Draw(im).text((x, y), text, font=font(size, bold), fill=tuple(map(int, color)), anchor=anchor)
    return np.array(im)


def spiral_of(strip, gaps=()):
    """The app's own spiral, from a strip (H x W x 3, RGB); the gaps are
    what the editor lays over it as paper-coloured spaces (t, width)."""
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "strip.png"
        cv2.imwrite(str(p), np.clip(strip, 0, 255).astype(np.uint8)[..., ::-1])
        bgra = icon.render_spiral([p])
    pic = bgra[..., [2, 1, 0, 3]].copy()
    s = icon.PIXELS_PER_UNIT
    for t, width in gaps:
        x, y = icon.spiral_point(t)
        dx, dy = x - icon.SIZE / 2, y - icon.SIZE / 2
        r = math.hypot(dx, dy)
        reach = icon.BAND / 2 + 1
        a, b = [(int((icon.SIZE / 2 + dx * (r + k) / r) * s), int((icon.SIZE / 2 + dy * (r + k) / r) * s)) for k in (-reach, reach)]
        hole = np.zeros(pic.shape[:2], np.uint8)
        cv2.line(hole, a, b, 255, max(1, round(width * s)))
        pic[..., 3] = np.where(hole > 0, 0, pic[..., 3])
    return pic
SR, HOP, BINS_OCT = 22050, 512, 36
FIFTHS = [(pc * 7) % 12 for pc in range(12)]  # pitch class -> place on the circle of fifths


def fifths_color(pos, strength=1.0):
    """Hue = place on the circle of fifths (cyclic, 0..12): keys that are
    close sound close and look close."""
    import colorsys
    return np.array(colorsys.hsv_to_rgb((pos % 12) / 12, 0.68 * strength, 0.78)) * 255
BASES = {"A": BLUE, "C": ORANGE, "G": AQUA, "T": WINE}
KD = dict(zip("IVLFCMAGTSWYPHEQDNKR", [4.5, 4.2, 3.8, 2.8, 2.5, 1.9, 1.8, -.4, -.7, -.8, -.9, -1.3, -1.6, -3.2, -3.5, -3.5, -3.5, -3.5, -3.9, -4.5]))
_STANDARD = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"
_TABLES = {1: _STANDARD, 11: _STANDARD, 2: "FFLLSSSSYY**CCWWLLLLPPPPHHQQRRRRIIMMTTTTNNKKSS**VVVVAAAADDEEGGGG"}
CODE = {}


def genetic_code(table: int) -> None:
    """What the codons mean from now on (NCBI's number of the code)."""
    CODE.clear()
    CODE.update({a + b + c: _TABLES[table][i * 16 + j * 4 + k] for i, a in enumerate("TCAG") for j, b in enumerate("TCAG") for k, c in enumerate("TCAG")})


genetic_code(1)
KIND_COLOR = [rgb("#35302c"), rgb("#8f8579"), rgb("#eda100"), rgb("#cfc5b6"), rgb("#e3ddd3")]
COMP = str.maketrans("ACGTN", "TGCAN")


def genome_word(seq, s, e, kind, rev, gene, product, color, cds):
    W = e - s
    c = Canvas(W)
    part = seq[s:e]
    mid = 82
    if kind == "CDS":
        cs, ce = cds[0], cds[1]
        code = seq[cs:ce]
        if rev:
            code = code.translate(COMP)[::-1]
        aa = "".join(CODE.get(code[i:i + 3], "X") for i in range(0, len(code) - 2, 3))
        kd = np.array([KD.get(a, 0) for a in aa])
        win = np.hanning(13)[1:-1]
        curve = np.convolve(np.pad(kd, 5, "edge"), win / win.sum(), "valid")
        pos = np.arange(len(kd)) * 3 + 1.5
        xs = (ce - cs - pos if rev else pos) + cs - s
        order = np.argsort(xs)
        xs, curve = xs[order], curve[order]
        gx = np.arange(0, W * 2) / 2
        gy = np.interp(gx, xs, curve, left=0, right=0) * 17
        for sign, col in ((1, rgb("#57504a")), (-1, rgb("#c4b8a6"))):
            h = np.clip(gy * sign, 0, 66)
            c.poly(np.vstack([np.column_stack([gx, mid - sign * h]), [[gx[-1], mid], [0, mid]]]), col)
        c.line([(0, mid), (W, mid)], INK, .6)
    elif kind in ("rRNA", "D-loop", "zwischen"):
        walk = np.cumsum([{"G": 1, "C": -1}.get(b, 0) for b in part]).astype(float)
        walk -= np.linspace(walk[0], walk[-1], len(walk))
        k = 46 / max(8, np.abs(walk).max())
        c.line([(0, mid), (W, mid)], GRID, 1)
        c.line(np.column_stack([np.arange(W), mid - walk * k]), color * .75, 2)
    # base picture per column of 90 bases
    n = max(1, round(W / 90))
    for g in range(n):
        a, b = W * g // n, W * (g + 1) // n
        size = min(50, (b - a) - 4)
        x0, y0 = (a + b) / 2 - size / 2, KEY + (GLYPH - size) / 2
        x = y = .5
        corner = {"A": (0, 1), "C": (0, 0), "G": (1, 0), "T": (1, 1)}
        c.line([(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size), (x0, y0)], GRID, 1)
        for base in part[a:b]:
            cx, cy = corner.get(base, (.5, .5))
            x, y = (x + cx) / 2, (y + cy) / 2
            c.dot(x0 + x * size, y0 + y * size, 1.3, BASES.get(base, MUTED))
    base = np.array([BASES.get(b, MUTED) for b in part])[None]
    c.image(np.repeat(base, 4, 0), 0, KEY + GLYPH, W, 34)
    gc = np.array([b in "GC" for b in part], float)
    k = min(31, len(gc))
    gc = np.convolve(gc, np.ones(k) / k, "same")
    c.image(heat((gc - .2) / .5)[None].repeat(2, 0), 0, KEY + GLYPH + 35, W, 11)
    c.poly([(0, 0), (W, 0), (W, 7), (0, 7)], color)
    img = c.out()
    if kind == "tRNA":
        letter = {"Leu": "L", "Ser": "S"}.get(product[5:8]) or {"Phe": "F", "Val": "V", "Ile": "I", "Gln": "Q", "Met": "M", "Trp": "W", "Ala": "A", "Asn": "N", "Cys": "C", "Tyr": "Y", "Asp": "D", "Lys": "K", "Gly": "G", "Arg": "R", "His": "H", "Glu": "E", "Thr": "T", "Pro": "P", "fMe": "M", "Sec": "U"}.get(product[5:8], "?")
        img = text_on(img, W / 2, mid, letter, 44, INK, True, "mm")
        if rev:
            img = text_on(img, W / 2, mid + 40, "←", 26, MUTED, False, "mm")
    else:
        label = {"D-loop": "Kontrollregion"}.get(kind, gene) + (" ←" if rev and kind == "CDS" else "")
        img = text_on(img, 5, 11, label, 24, INK, True)
    first = 90
    if cds:  # a line divides between codons, also where genes overlap or run backwards
        first += ((cds[1] if rev else cds[0]) - s - 90) % 3
    return (img, [0, *range(first, W - 45, 90), W])


def read_mitdb(base: Path):
    raw = np.frombuffer(base.with_suffix(".dat").read_bytes(), np.uint8).reshape(-1, 3).astype(int)
    a = raw[:, 0] | ((raw[:, 1] & 0x0F) << 8)
    b = raw[:, 2] | ((raw[:, 1] & 0xF0) << 4)
    sig = np.stack([np.where(v > 2047, v - 4096, v) for v in (a, b)])
    ann = base.with_suffix(".atr").read_bytes()
    i, t, out = 0, 0, []
    while i + 1 < len(ann):
        word = ann[i] | ann[i + 1] << 8
        code, delta = word >> 10, word & 1023
        i += 2
        if word == 0:
            break
        if code == 59:
            t += ((ann[i] | ann[i + 1] << 8) << 16) | (ann[i + 2] | ann[i + 3] << 8)
            i += 4
        elif code == 63:
            out[-1][2] = ann[i:i + delta].split(b"\0")[0].decode()
            i += delta + delta % 2
        elif code in (60, 61, 62):
            pass
        else:
            t += delta
            out.append([t, code, ""])
    return (sig - 1024) / 200, out


def ecg_word(sig, beats, group, edge, fs, px, color_of):
    s, e = edge(group[0]), edge(group[-1] + 1)
    W = (e - s) / fs * px
    c = Canvas(W)
    xs = np.arange(e - s) / fs * px
    mid, k = 100, 27
    c.line([(0, mid), (W, mid)], GRID, 1)
    c.line(np.column_stack([xs, np.clip(mid - sig[1, s:e] * k, 2, KEY - 2)]), rgb("#b5aca0"), 1)
    for i in group:
        a, b = edge(i), edge(i + 1)
        color = color_of(beats[i][1])
        x = (np.arange(a, b + 1) - s) / fs * px
        curve = mid - sig[0, a:b + 1] * k
        c.line(np.column_stack([x[:len(curve)], np.clip(curve, 1, KEY - 1)]), color, 2.4)
        seg, lag = sig[0, a:b], 14
        if b - a <= lag + 1:
            continue
        cx, cy = (x[0] + x[-1]) / 2, KEY + GLYPH / 2 + 9
        c.line(np.column_stack([cx - 8 + seg[:-lag] * 11, cy + 2 - seg[lag:] * 11]), color, 1.5)
    top = diverging(sig[0, s:e] / 1.0)[None].repeat(2, 0)
    low = diverging(sig[1, s:e] / 1.0)[None].repeat(2, 0)
    c.image(top, 0, KEY + GLYPH, W, 23)
    c.image(low, 0, KEY + GLYPH + 23, W, 23)
    return (c.out(), [0, *[(edge(i) - s) / fs * px for i in group[1:]], W])


def gw_word(white, E, fs, a, b, px):
    W = (b - a) * px
    c = Canvas(W)
    s, e = int(a * fs), int(b * fs)
    v = np.clip((E[:, s // 8:e // 8] - 2) / 30, 0, 1) ** .6
    c.image(heat(v * .85, ORANGE)[::-1], 0, 0, W, KEY)
    xs = np.arange(e - s) / fs * px
    c.line(np.column_stack([xs, np.clip(KEY / 2 - white[s:e] * 9, 2, KEY - 2)]), INK, 2.4 if px > 1000 else .8)
    n = max(1, round(W / 72))
    for g in range(n):
        p, q = s + (e - s) * g // n, s + (e - s) * (g + 1) // n
        seg, lag = white[p:q + 12], 12
        cx, cy = (g + .5) * W / n, KEY + GLYPH / 2
        if W > 40:
            c.line(np.column_stack([cx + np.clip(seg[:-lag] * 4, -28, 28), cy - np.clip(seg[lag:] * 4, -28, 28)]), BLUE, 1)
    c.image(heat(v)[::-1], 0, KEY + GLYPH, W, STRIP)
    cols = max(1, round(W / 150))
    return (c.out(), [W * i / cols for i in range(cols + 1)])


def flux_color(v):
    c = diverging(v / 130)
    dark = np.clip((-v - 400) / 3000, 0, 1)[..., None]
    return c * (1 - dark) + INK * dark


def kepler_strip(cyc, F, k0, k1):
    W = 9000
    x = ((cyc - k0) / (k1 - k0) * W).astype(int).clip(0, W - 1)
    v = np.full(W, np.nan)
    v[x] = F
    ok = np.flatnonzero(np.isfinite(v))
    idx = np.arange(W)
    near = ok[np.clip(np.searchsorted(ok, idx), 0, len(ok) - 1)]
    col = flux_color(v[near])
    col[np.abs(near - idx) > 12] = GRID
    return np.repeat(col[None], 8, 0)


def period_spiral(cyc, F, k0, k1, size=1400):
    turns = k1 - k0
    yy, xx = np.mgrid[0:size, 0:size] + .5
    dx, dy = xx - size / 2, yy - size / 2
    r = np.hypot(dx, dy) / (size / 2)
    ang = (np.arctan2(dx, -dy) / (2 * np.pi)) % 1
    outer, inner = .98, .14
    pitch = (outer - inner) / turns
    k = np.floor((outer - r) / pitch - ang)
    c = k + ang
    edge = ((outer - r) / pitch - ang) % 1
    inside = (c >= 0) & (c < turns) & (k >= 0)
    order = np.argsort(cyc)
    cs, fs_ = cyc[order], F[order]
    look = k0 + c
    j = np.clip(np.searchsorted(cs, look), 1, len(cs) - 1)
    j = np.where(np.abs(cs[j] - look) < np.abs(cs[j - 1] - look), j, j - 1)
    missing = np.abs(cs[j] - look) > .03
    smooth = np.convolve(fs_, np.ones(3) / 3, "same")
    v = np.where(np.abs(fs_) > 600, fs_, smooth)
    col = flux_color(v[j])
    col[missing] = GRID
    col[edge < .06] = PAPER
    out = np.dstack([col, inside * 255.0]).clip(0, 255).astype(np.uint8)
    return cv2.resize(out, (980, 980), interpolation=cv2.INTER_AREA)


def kepler_word(cyc, F, k, depth, wide=440, zoom=15):
    W = wide
    sel = (cyc >= k) & (cyc <= k + 1)
    x, v = (cyc[sel] - k) * W, F[sel]
    o = np.argsort(x)
    x, v = x[o], v[o]
    c = Canvas(W)
    y = 22 - v / depth * 105
    for piece in np.split(np.arange(len(x)), np.flatnonzero(np.diff(x) > W * .06) + 1):
        if len(piece) < 2:
            continue
        c.line(np.column_stack([x[piece], y[piece]]), INK, 2.2)
        sm = np.convolve(np.pad(np.clip(v[piece], -400, 400), 2, "edge"), np.ones(5) / 5, "valid")
        gy = KEY + 30 - np.clip(sm * 105 / depth * zoom, -28, 28)
        calm = np.abs(x[piece] / W - .25) > .055
        for run in np.split(np.arange(len(piece)), np.flatnonzero(np.diff(calm.astype(int))) + 1):
            if len(run) > 1 and calm[run[0]]:
                c.line(np.column_stack([x[piece][run], gy[run]]), ORANGE, 1.6)
        for px_, vy in zip(x[piece], y[piece]):
            c.dot(px_, vy, 1.6, BLUE)
    c.line([(0, KEY + 30), (W, KEY + 30)], GRID, .8)
    gx = np.arange(int(W))
    if not len(x):  # nothing measured during this orbit
        c.image(np.broadcast_to(GRID, (2, 2, 3)), 0, KEY + GLYPH, W, STRIP)
        return (c.out(), [0, W / 2, W])
    j = np.clip(np.searchsorted(x, gx), 0, len(x) - 1)
    col = flux_color(v[j])
    col[np.abs(x[j] - gx) > W * .04] = GRID
    c.image(col[None].repeat(2, 0), 0, KEY + GLYPH, W, STRIP)
    return (c.out(), [0, W / 2, W])  # not at 1/4: that is the transit


def cern_strip(D, a, b, width):
    dphi = np.abs((D[a:b, 5] - D[a:b, 6] + np.pi) % (2 * np.pi) - np.pi) / np.pi
    x = (np.arange(b - a) / (b - a) * width).astype(int)
    h, _, _ = np.histogram2d(dphi, x, bins=(24, np.arange(width + 1)), range=None if False else [[0, 1], [0, width]])
    kernel = np.ones(max(1, min(25, width // 8)))
    h = np.array([np.convolve(r, kernel / len(kernel), "same") for r in h])
    h /= h.sum(0, keepdims=True) + 1e-9
    return heat(np.clip(h / .4, 0, 1) ** .7)[::-1].repeat(2, 0)


def cern_word(D, a, b, name, per_px, logs=(3.0, 5.75)):
    W = max(60, (b - a) / per_px)
    c = Canvas(W)
    m = D[a:b, 0]
    color = ORANGE if name else rgb("#9c9284")
    bins = max(12, int(W / 5))
    log = m[-1] / m[0] > 1.5
    e = np.geomspace(m[0], m[-1] + 1e-6, bins + 1) if log else np.linspace(m[0], m[-1] + 1e-6, bins + 1)
    h, _ = np.histogram(m, e)
    dens = h / np.diff(np.log(e))  # events per relative mass step: one scale for all words
    y = KEY - 4 - np.clip((np.log10(dens + 1) - logs[0]) / (logs[1] - logs[0]), 0, 1) * (KEY - 50)
    xs = np.linspace(0, W, bins + 1)
    for i in range(bins):
        c.poly([(xs[i] + .4, KEY), (xs[i] + .4, y[i]), (xs[i + 1] - .4, y[i]), (xs[i + 1] - .4, KEY)], color)
    n = max(1, round(W / 60))
    for g in range(n):
        p = a + (b - a) * g // n
        ev = D[p:p + 30]
        cx, cy = (g + .5) * W / n, KEY + GLYPH / 2
        c.ring(cx, cy, 27)
        for r in ev:
            for px_, py_ in ((r[1], r[2]), (r[3], r[4])):
                pt = math.hypot(px_, py_)
                L = 27 * min(1, math.log1p(pt) / math.log1p(60))
                c.line([(cx, cy), (cx + px_ / pt * L, cy - py_ / pt * L)], color, .8)
    c.image(cern_strip(D, a, b, max(20, int(W))), 0, KEY + GLYPH, W, STRIP)
    img = c.out()
    if name:
        img = text_on(img, 4, 0, name, 25, INK, True)
    if W > 200:
        img = text_on(img, 4, 30 if name else 4, f"{m[0]:.1f}–{m[-1]:.1f} GeV".replace(".", ","), 20, MUTED)
    cols = max(1, round(W / 120))
    return (img, [W * i / cols for i in range(cols + 1)])


def pulse_word(cyc, F, drawn, k, swing, wide=330):
    """One beat of a pulsating star; the light's rise at a quarter."""
    W = wide
    sel = (cyc >= k - .04) & (cyc <= k + 1.04)
    x, v, d = (cyc[sel] - k) * W, F[sel], drawn[sel]
    o = np.argsort(x)
    x, v, d = x[o], v[o], d[o]
    c = Canvas(W)
    gx = np.arange(W)
    if len(x) < 2:
        c.image(np.broadcast_to(GRID, (2, 2, 3)), 0, KEY + GLYPH, W, STRIP)
        return (c.out(), [0, W / 2, W])
    y = KEY / 2 - v / swing * 110
    c.line([(0, KEY / 2), (W, KEY / 2)], GRID, .8)
    c.line([(0, KEY + GLYPH / 2), (W, KEY + GLYPH / 2)], GRID, .8)
    for piece in np.split(np.arange(len(x)), np.flatnonzero(np.diff(x) > W * .16) + 1):
        if len(piece) < 2:
            continue
        c.line(np.column_stack([x[piece], y[piece]]), INK, 2.2)
        rate = np.gradient(v[piece], x[piece]) / swing * W
        c.line(np.column_stack([x[piece], KEY + GLYPH / 2 - np.clip(rate * 4, -28, 28)]), ORANGE, 1.6)
        for px_, vy in zip(x[piece], y[piece]):
            c.dot(px_, vy, 2, BLUE)
    j = np.clip(np.searchsorted(x, gx), 0, len(x) - 1)
    col = diverging(np.interp(gx, x, d) / 130)
    col[np.abs(x[j] - gx) > W * .12] = GRID
    c.image(col[None].repeat(2, 0), 0, KEY + GLYPH, W, STRIP)
    return (c.out(), [0, W / 2, W])


def higgs_word(events):
    """Events with four leptons side by side."""
    one = 130
    c = Canvas(one * len(events))
    for i, (mass, _, m1, m2, leptons) in enumerate(events):
        cx, cy = (i + .5) * one, 24 + (KEY - 24) / 2
        tone = WINE if 120 <= mass < 130 else MUTED
        c.ring(cx, cy, 58, tone if 120 <= mass < 130 else GRID, 1.5)
        for pid, x, y, _ in leptons:
            pt = math.hypot(x, y)
            length = 58 * min(1, math.log1p(pt) / math.log1p(150))
            c.line([(cx, cy), (cx + x / pt * length, cy - y / pt * length)], BLUE if abs(pid) == 13 else ORANGE, 2.6)
        for j, m in enumerate((m1, m2)):
            top = KEY + 10 + j * 24
            w = (one - 24) * min(1, m / 100)
            c.poly([(cx - one / 2 + 12, top), (cx - one / 2 + 12 + w, top), (cx - one / 2 + 12 + w, top + 14), (cx - one / 2 + 12, top + 14)], tone)
        z = cx - one / 2 + 12 + (one - 24) * .912
        c.line([(z, KEY + 5), (z, KEY + 53)], INK, 1)
        for j, (pid, _, _, energy) in enumerate(sorted(leptons, key=lambda v: -v[3])):
            h = STRIP * min(1, max(.05, math.log1p(energy) / math.log1p(400)))
            x0 = cx - one / 2 + 12 + j * (one - 24) / 4
            c.poly([(x0, HEIGHT), (x0 + (one - 24) / 4 - 2, HEIGHT), (x0 + (one - 24) / 4 - 2, HEIGHT - h), (x0, HEIGHT - h)], BLUE if abs(pid) == 13 else ORANGE)
    img = c.out()
    for i, (mass, *_) in enumerate(events):
        img = text_on(img, (i + .5) * one, 0, f"{mass:.0f}", 20, WINE if 120 <= mass < 130 else MUTED, 120 <= mass < 130, "ma")
    return (img, [one * i for i in range(len(events) + 1)])
