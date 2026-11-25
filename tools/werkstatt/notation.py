"""Drawing music: notes as notes, voices as lines, rhythm by its energy,
dynamics, tempo, and the circle of fifths with the key in it.

Time runs evenly in every picture (PX per second), as it was played.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter1d

import harmony
from pictures import GRID, INK, MUTED, ORANGE, PAPER, SS, Canvas, fifths_color, font, rgb

# soprano, alto, tenor, bass (validated: apart also for the colour-blind), a fifth
VOICES = [rgb("#d1480f"), rgb("#2a78d6"), rgb("#0e9a80"), rgb("#8a1f5c"), rgb("#57504a")]
STAFF = rgb("#cbc1b3")
BAR = rgb("#b3a797")
SHARPS = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B, as steps
# diatonic step and accidental of a pitch class, with sharps and with flats
SHARP = [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (3, 0), (3, 1), (4, 0), (4, 1), (5, 0), (5, 1), (6, 0)]
FLAT = [(0, 0), (1, -1), (1, 0), (2, -1), (2, 0), (3, 0), (4, -1), (4, 0), (5, -1), (5, 0), (6, -1), (6, 0)]


@dataclass
class Mark:
    """A note as drawn."""
    start: float
    end: float
    step: int  # 0 = middle C
    sign: str  # accidental
    log: int  # 0 whole, 1 half, 2 quarter, 3 eighth ...
    dots: int
    voice: int  # -1: none
    weight: float  # how loud, 0..1
    beat: int = 0  # notes of one beat are beamed together
    up: bool = True
    small: bool = False
    tied: bool = False


def signature(key: int) -> dict[int, int]:
    """Accidental per step (0 = C) in a key."""
    n, _ = harmony.place(key)
    n = n if n <= 6 else n - 12
    if n >= 0:
        return {s: 1 for s in SHARPS[:n]}
    return {s: -1 for s in SHARPS[::-1][:-n]}


def spell(pitch: int, key: int) -> tuple[int, int]:
    """Step and alteration: within the key as written, else sharpened or
    flattened as the key leans."""
    sig = signature(key)
    for step, pc in enumerate((0, 2, 4, 5, 7, 9, 11)):
        if (pc + sig.get(step, 0)) % 12 == pitch % 12:
            alter = sig.get(step, 0)
            return 7 * ((pitch - alter) // 12 - 5) + step, alter
    n, _ = harmony.place(key)
    step, alter = (FLAT if 6 < n < 12 else SHARP)[pitch % 12]
    return 7 * ((pitch - alter) // 12 - 5) + step, alter


def accidental(step: int, alter: int, key: int) -> str:
    here = signature(key).get(step % 7, 0)
    if alter == here:
        return ""
    return {1: "♯", -1: "♭", 0: "♮", 2: "♯♯", -2: "♭♭"}.get(alter, "")


_glyphs: dict = {}


def stamp(c: Canvas, text, x, y, size, color, anchor="mm"):
    """Text onto a canvas, quickly."""
    key = (text, size)
    if key not in _glyphs:
        f = font(size * SS)
        box = f.getbbox(text, anchor="ls")
        w, h = box[2] - box[0] + 4, box[3] - box[1] + 4
        im = Image.new("L", (w, h))
        ImageDraw.Draw(im).text((2 - box[0], 2 - box[1]), text, font=f, fill=255, anchor="ls")
        _glyphs[key] = np.array(im)
    m = _glyphs[key]
    h, w = m.shape
    X = int(round(x * SS - (w / 2 if anchor[0] == "m" else 0 if anchor[0] == "l" else w)))
    Y = int(round(y * SS - h / 2))
    x0, y0, x1, y1 = max(0, X), max(0, Y), min(c.a.shape[1], X + w), min(c.a.shape[0], Y + h)
    if x1 > x0 and y1 > y0:
        a = m[y0 - Y:y1 - Y, x0 - X:x1 - X, None] / 255
        c.a[y0:y1, x0:x1] = (c.a[y0:y1, x0:x1] * (1 - a) + np.asarray(color) * a).astype(np.uint8)


def head(c: Canvas, x, y, ry, color, hollow=False, whole=False):
    rx = ry * (1.55 if whole else 1.28)
    p = tuple(int(round(v * SS * 16)) for v in (x, y))
    ax = lambda a, b: (int(a * SS * 16), int(b * SS * 16))
    angle = 0 if whole else -22
    cv2.ellipse(c.a, p, ax(rx, ry), angle, 0, 360, tuple(map(int, color)), -1, cv2.LINE_AA, 4)
    if hollow:
        cv2.ellipse(c.a, p, ax(rx * (.62 if whole else .82), ry * (.72 if whole else .42)), angle + (60 if whole else -8), 0, 360, tuple(map(int, PAPER)), -1, cv2.LINE_AA, 4)


class Staff:
    """Two staves with middle C between them, and what is above and below."""

    def __init__(self, steps, height):
        self.h = height
        lo, hi = min(-12, int(np.percentile(steps, .5)) - 2), max(12, int(np.percentile(steps, 99.5)) + 2)
        self.lo, self.hi = lo, hi
        self.sp = min(4.6, (height - 12) / (hi - lo))
        self.top = (height - self.sp * (hi - lo)) / 2

    def y(self, step):
        return self.top + (self.hi - step) * self.sp

    def lines(self, c, W, bars):
        for s in (2, 4, 6, 8, 10, -2, -4, -6, -8, -10):
            c.line([(0, self.y(s)), (W, self.y(s))], STAFF, .7)
        for x in bars:
            c.line([(x, self.y(10)), (x, self.y(-10))], BAR, .9)


def draw_notes(c: Canvas, staff: Staff, marks: list[Mark], x, a, b):
    ry = staff.sp * .93
    thin = rgb("#4a433d")
    here = [m for m in marks if m.end > a - .05 and m.start < b]
    for m in here:
        if m.start < a - .01:
            continue
        X, Y = float(x(m.start)) + 5, staff.y(m.step)
        r = ry * (.62 if m.small else 1.0)
        color = INK if m.voice >= 0 else rgb("#a89e91")
        if m.voice < 0:
            r *= .72
        for s in list(range(12, m.step + 1, 2)) + list(range(-12, m.step - 1, -2)) + ([0] if m.step in (0,) else []):
            c.line([(X - r * 2, staff.y(s)), (X + r * 2, staff.y(s))], thin, .8)
        if m.sign:
            stamp(c, m.sign, X - r * 2.6, Y, 11 if not m.small else 8, color)
        head(c, X, Y, r, color, hollow=m.log <= 1, whole=m.log == 0)
        for d in range(m.dots):
            c.dot(X + r * 2 + 3 * d, Y - (staff.sp * .5 if m.step % 2 == 0 else 0), 1.1, color)
    # stems, beams, flags
    groups: dict = {}
    for m in here:
        if m.log >= 1 and m.voice >= 0 and not m.small and m.start >= a - .01:
            groups.setdefault((m.voice, m.up, m.beat if m.log >= 3 else (m.beat, m.start)), []).append(m)
    reach = 5.6 * staff.sp
    parts = []
    for (_, up, _), ms in groups.items():
        ms.sort(key=lambda m: m.start)
        # short beams only
        part = []
        for m in ms:
            if part and (len(part) >= 6 or x(m.start) - x(part[0].start) > 150 or x(m.start) - x(part[-1].start) > 62):
                parts.append((up, part))
                part = []
            part.append(m)
        parts.append((up, part))
    for up, ms in parts:
        sign = -1 if up else 1
        xs = np.array([float(x(m.start)) + 5 + (ry * 1.18 if up else -ry * 1.18) for m in ms])
        ys = np.array([staff.y(m.step) for m in ms])
        if len(ms) > 1 and ms[0].log >= 3 and xs[-1] - xs[0] > 3:
            # one straight beam, gently sloped, clear of every head
            slope = float(np.clip((ys[-1] - ys[0]) / (xs[-1] - xs[0]), -.18, .18))
            base = (ys - slope * xs) + sign * reach * .8
            off = base.min() if up else base.max()
            tips = off + slope * xs
            for X, Y, T in zip(xs, ys, tips):
                c.line([(X, Y), (X, T)], thin, .9)
            for level in range(3, 1 + max(m.log for m in ms)):
                shift = -sign * (level - 3) * 4.2
                i = 0
                while i < len(ms):
                    if ms[i].log < level:
                        i += 1
                        continue
                    j = i
                    while j + 1 < len(ms) and ms[j + 1].log >= level:
                        j += 1
                    x0, x1 = xs[i], xs[j]
                    if i == j:
                        x0, x1 = (xs[i] - 6, xs[i]) if i else (xs[i], xs[i] + 6)
                    y0, y1 = off + slope * x0 + shift, off + slope * x1 + shift
                    c.poly([(x0, y0), (x1, y1), (x1, y1 - sign * 2.6), (x0, y0 - sign * 2.6)], thin)
                    i = j + 1
        else:
            for m, X, Y in zip(ms, xs, ys):
                T = Y + sign * reach
                c.line([(X, Y), (X, T)], thin, .9)
                for f in range(max(0, m.log - 2)):
                    t = T - sign * f * 4.6
                    c.line([(X, t), (X + 3.2, t - sign * 4), (X + 5, t - sign * 8)], thin, 1.5)


def draw_voices(c: Canvas, staff: Staff, marks: list[Mark], x, a, b, loud, wide=1.0, dots=False):
    """Every voice one line, breathing with the loudness."""
    count = 1 + max([m.voice for m in marks], default=-1)
    for v in range(count - 1, -1, -1):
        ms = sorted((m for m in marks if m.voice == v and not m.small), key=lambda m: m.start)
        ms = [m for m in ms if m.end > a - 1.5 and m.start < b + 1.5]
        runs, run = [], []
        for m in ms:
            if run and (m.start - run[-1].end > .4 or abs(m.step - run[-1].step) > 12):
                runs.append(run)
                run = []
            if run and m.start - run[-1].start < .03:
                continue  # two at once: the line follows the first
            run.append(m)
        if run:
            runs.append(run)
        color = VOICES[min(v, len(VOICES) - 1)]
        for run in runs:
            if len(run) < 2 and run[0].end - run[0].start < .25:
                continue
            t = np.arange(run[0].start, run[-1].end, .008)
            if len(t) < 4:
                continue
            starts = np.array([m.start for m in run])
            idx = np.clip(np.searchsorted(starts, t, "right") - 1, 0, len(run) - 1)
            steps = np.array([m.step for m in run])[idx].astype(float)
            gap = float(np.median(np.diff(starts))) if len(starts) > 1 else .3
            steps = gaussian_filter1d(steps, max(1.5, min(7.0, gap / .008 * .16)), mode="nearest")
            keep = (t >= a - .2) & (t <= b + .2)
            if keep.sum() < 4:
                continue
            px, py = x(t[keep]) + 5, staff.y(steps[keep])
            lv = loud(t[keep])
            for k in range(0, len(px) - 3, 6):
                c.line(np.column_stack([px[k:k + 8], py[k:k + 8]]), color, wide * (1.3 + 2.6 * float(lv[k])))
            if dots:
                for m in run:
                    if a <= m.start < b:
                        c.dot(float(x(m.start)) + 5, staff.y(m.step), 2.6 * wide, color)


# ------------------------------------------------------------------- timpani
COPPER = rgb("#9a5f2a")


def kettledrum(c: Canvas, x, y, r=10.0):
    """A timpano: bowl, rim, feet, two mallets. x, y: middle of the rim."""
    an = np.linspace(0, np.pi, 24)
    c.poly(np.column_stack([x + r * np.cos(an), y + r * .95 * np.sin(an)]), COPPER)
    c.poly([(x - r * 1.12, y - r * .18), (x + r * 1.12, y - r * .18), (x + r * 1.12, y + r * .12), (x - r * 1.12, y + r * .12)], INK)
    for dx in (-.55, 0, .55):
        c.line([(x + dx * r * .7, y + r * (.95 - abs(dx) * .5)), (x + dx * r, y + r * 1.25)], INK, 1.2)
    for s in (-1, 1):
        c.line([(x + s * r * 1.0, y - r * 1.15), (x + s * r * .28, y - r * .35)], INK, 1.1)
        c.dot(x + s * r * .28, y - r * .38, 1.9, INK)


def timpani(c: Canvas, rolls, strokes, x, a, b, h, loud):
    """Rolls as "tr" with its wave, as tall as it is loud; single strokes as
    a drum each."""
    y = h - 17
    for s, e in rolls:
        if e <= a or s >= b:
            continue
        at = 14.0
        if s >= a - .01:
            X = float(x(s)) + 13
            kettledrum(c, X, y - 2)
            stamp(c, "tr", X + 15, y - 1, 13, INK, "lm")
            at = 31.0
        x0, x1 = max(0.0, float(x(s)) + at) if s >= a - .01 else 0.0, min(float(c.w), float(x(e)))
        if x1 - x0 > 4:
            px = np.arange(x0, x1, .7)
            t = a + px / float(x(a + 1) - x(a))
            amp = 1.5 + 8 * loud(t) ** 1.3
            c.line(np.column_stack([px, y + amp * np.sin(px * 2 * np.pi / 7.5)]), COPPER, 1.8)
    last = -99.0
    for t in strokes:
        if a <= t < b:
            X = float(x(t)) + 9
            if X - last > 17:
                kettledrum(c, X, y - 2, 8)
                last = X


# ------------------------------------------------------------------- rhythm
def rhythm(c: Canvas, strokes, beats, bars, x, a, b, h):
    """`strokes`: (time, energy 0..1, sharpness 0..1, low) of every attack,
    on one scale for all pieces. Hard and strong: a black wedge. Soft: a
    flat wave. Nothing there: nothing."""
    W, mid = c.w, h * .62
    up, down = mid - 3, h - mid - 5
    for t in bars:
        c.line([(x(t), 4), (x(t), h - 4)], BAR, 1.0)
    c.line([(0, mid), (W, mid)], GRID, 1)
    for low, sign, reach in ((False, -1, up), (True, 1, down)):
        some = [s for s in strokes if s[3] == low and a - 1 < s[0] < b + .5]
        for i, (t, e, sharp, _) in enumerate(some):
            nxt = some[i + 1][0] if i + 1 < len(some) else t + .8
            gap = float(np.clip(nxt - t, .08, 1.4))
            # energy decides the size, sharpness the shape
            size = reach * e ** .85
            if size < .8:
                continue
            soft = 1 - sharp
            rise = .012 + soft * .42 * gap
            fall = gap * (.30 + .55 * soft)
            u = np.linspace(0, 1, 14)
            left = np.column_stack([t - rise * .5 + rise * u, u ** (1 + soft) if soft > .5 else u])
            right = np.column_stack([t + rise * .5 + fall * u, (1 - u) ** (2.2 - 1.2 * soft)])
            if soft > .5:  # a wave
                left[:, 1] = .5 - .5 * np.cos(np.pi * u)
                right[:, 1] = .5 + .5 * np.cos(np.pi * u)
            pts = np.vstack([left, right])
            ink = float(np.clip(.22 + .95 * e * (.45 + .55 * sharp), 0, 1))
            base = ORANGE * .85 if low else INK
            poly = np.column_stack([x(pts[:, 0]), mid + sign * size * pts[:, 1]])
            c.poly(np.vstack([poly, [[poly[-1, 0], mid], [poly[0, 0], mid]]]), base * ink + PAPER * (1 - ink))
    for t in beats:
        if a - .02 <= t < b - .02:
            one = len(bars) and np.min(np.abs(np.asarray(bars) - t)) < .07
            c.line([(x(t), h - 3), (x(t), h - (9 if one else 5))], INK if one else MUTED, 1.8 if one else 1)


# ----------------------------------------------------------------- dynamics
# against 5 LU below the loudest passages of the work
MARKS = [(-99, "ppp"), (-21, "pp"), (-14, "p"), (-9, "mp"), (-5, "mf"), (-1, "f"), (2.5, "ff")]


def dynamic_mark(level):
    """Loudness as musicians would say it."""
    return [m for lim, m in MARKS if level >= lim][-1]


def dynamics(c: Canvas, t, level, x, a, b, h, labels):
    """A ribbon as thick as it is loud, dark when loud. `level` in LU
    against the loudness of the whole work."""
    keep = (t >= a - .3) & (t <= b + .3)
    tt, lv = t[keep], level[keep]
    if len(tt) < 2:
        return
    mid = h * .5
    size = np.clip((lv + 28) / 36, .02, 1) ** 1.25 * (h * .46)
    for i in range(len(tt) - 1):
        k = float(np.clip((lv[i] + 26) / 34, .12, 1)) ** 1.3
        x0, x1 = float(x(tt[i])), float(x(tt[i + 1])) + .6
        c.poly([(x0, mid - size[i]), (x1, mid - size[i + 1]), (x1, mid + size[i + 1]), (x0, mid + size[i])], INK * k + PAPER * (1 - k))
    for time, text in labels:
        if a <= time < b:
            X = float(x(time)) + 3
            w = 9 * len(text)
            c.poly([(X - 1, mid - 9), (X + w + 2, mid - 9), (X + w + 2, mid + 9), (X - 1, mid + 9)], PAPER)
            stamp(c, text, X, mid, 13, INK, "lm")


def tempo(c: Canvas, t, bpm, base, x, a, b, h, labels):
    """The tempo against the basic tempo (the line): above = faster. Where
    there is no pulse, nothing."""
    mid = h * .6
    c.line([(0, mid), (c.w, mid)], rgb("#d6cdbf"), 1)
    tt = np.arange(a, b + .1, .1)
    ok = ~np.isnan(bpm)
    if ok.sum() > 1:
        here = np.interp(tt, t, ok.astype(float)) > .5
        y = mid - np.clip(np.log2(np.interp(tt, t[ok], bpm[ok]) / base) / .9, -1, 1) * h * .38
        X = x(tt)
        for run in np.split(np.arange(len(tt)), np.flatnonzero(np.diff(here.astype(int))) + 1):
            if len(run) > 1 and here[run[0]]:
                c.poly(np.vstack([np.column_stack([X[run], y[run]]), [[X[run[-1]], mid], [X[run[0]], mid]]]), rgb("#dbe7f5"))
                c.line(np.column_stack([X[run], y[run]]), rgb("#2a78d6"), 1.8)
    for time, text in labels:
        if a - .01 <= time < b:
            stamp(c, text, float(x(time)) + 2, 8, 11, MUTED, "lm")


# ------------------------------------------------------------------ harmony
def key_color(key):
    place, major = harmony.place(key)
    return fifths_color(place, 1.0) if major else fifths_color(place, .8) * .62


def circle(c: Canvas, cx, cy, R, key, sure, chords, label=True):
    """The circle of fifths, C on top, sharps to the right: major outside,
    minor inside. The key is filled, the chords of the passage are the way
    through it, the thick dot the last one."""
    place, major = harmony.place(key)
    inner, ring = R * .56, R * .94
    seg = lambda p, r0, r1: [(cx + r * math.sin(an), cy - r * math.cos(an)) for r, ans in ((r1, np.linspace(p - .5, p + .5, 9)), (r0, np.linspace(p + .5, p - .5, 9))) for an in ans * math.pi / 6]
    for p in range(12):
        # related keys shine faintly
        near = min((p - place) % 12, (place - p) % 12)
        tint = {0: .42, 1: .22}.get(near, .10)
        hue = fifths_color(p)
        c.poly(seg(p, inner + .6, ring), hue * tint + PAPER * (1 - tint))
        c.poly(seg(p, R * .2, inner - .6), hue * .62 * tint * .9 + PAPER * (1 - tint * .9))
    k = .45 + .55 * sure
    col = key_color(key)
    c.poly(seg(place, *((inner + .6, ring) if major else (R * .2, inner - .6))), col * k + PAPER * (1 - k))
    c.ring(cx, cy, ring, rgb("#b3a797"), .7)
    c.ring(cx, cy, inner, rgb("#d6cdbf"), .7)
    pts = []
    for ch in chords:
        t, q = harmony.CHORD_LIST[ch]
        minor = q in ("m", "m7", "dim")
        pl = harmony.FIFTHS[(t + 3) % 12] if minor else harmony.FIFTHS[t]
        r = (R * .38 if minor else R * .75)
        pts.append((cx + r * math.sin(pl * math.pi / 6), cy - r * math.cos(pl * math.pi / 6)))
    if len(pts) > 1:
        c.line(pts, INK, 1.1)
    for i, p in enumerate(pts):
        c.dot(*p, 2.8 if i == len(pts) - 1 else 1.7, INK)
    if label:
        stamp(c, harmony.name(key) + ("" if sure > .25 else "?"), cx + R + 5, cy - 9, 13, INK, "lm")
