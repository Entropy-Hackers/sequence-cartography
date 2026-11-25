"""A score laid on a recording.

The notes come from noten/notes.ily (one line per note head, repeats written
out). Here they get voices -- lines that belong together -- and, by dynamic
time warping against the recording, the time each was played.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np
from numba import njit

STEP_PC = (0, 2, 4, 5, 7, 9, 11)
FRAME = 0.02  # s, of the alignment
SR, HOP = 22050, 441


@dataclass
class Note:
    onset: float  # in whole notes, from the beginning, repeats included
    length: float
    grace: float  # < 0: ornament before the onset
    pitch: int  # MIDI
    step: int  # diatonic, 0 = middle C
    alter: int
    log: int  # 0 whole, 1 half, 2 quarter, ...
    dots: int
    staff: int  # 0 upper, 1 lower
    context: tuple
    bar: int
    position: float  # in the bar
    tie: bool  # goes on into the next note
    origin: str
    tied: bool = False  # goes on from the one before: not struck
    voice: int = -1
    start: float = 0.0  # s, as played
    end: float = 0.0
    trill: bool = False
    extra: dict = field(default_factory=dict)


def frac(text):
    return float(Fraction(text))


def read(path: Path) -> list[Note]:
    out, seen = [], set()
    for line in path.read_text().splitlines():
        f = line.split("\t")
        if f[13] == "1":
            continue  # hidden: another voice shows it
        octave, name, alter = int(f[2]), int(f[3]), round(frac(f[4]) * 2)
        origin, arts = f[15].split("|")
        length = float(Fraction(1, 2 ** int(f[5])) * (2 - Fraction(1, 2 ** int(f[6]))) * Fraction(f[7]))
        n = Note(onset=frac(f[0]), length=length, grace=frac(f[1]), pitch=60 + 12 * octave + STEP_PC[name] + alter,
                 step=7 * octave + name, alter=alter, log=int(f[5]), dots=int(f[6]), staff=int(f[8] == "lower"), context=(f[9],),
                 bar=int(f[11]), position=frac(f[12]), tie=f[14] == "1", origin=origin,
                 trill=any(k in arts for k in ("trill", "prall", "mordent", "turn")))
        key = (n.onset, n.grace, n.pitch, n.staff, n.length, n.voice, f[9])
        if key not in seen:
            seen.add(key)
            out.append(n)
    out.sort(key=lambda n: (n.onset, n.grace, n.pitch))
    # ties: the next note of the same pitch that begins where this one ends
    begin = defaultdict(list)
    for n in out:
        begin[(round(n.onset * 1920), n.pitch)].append(n)
    for n in out:
        if n.tie and n.grace == 0:
            for m in begin.get((round((n.onset + n.length) * 1920), n.pitch), []):
                if not m.tied and m.grace == 0:
                    m.tied = True
                    break
    return out


def voices(notes: list[Note], names: dict[str, str] | None = None) -> int:
    """Number the lines that run through, from top to bottom. A short
    stretch in a context of its own joins the line that rests just then."""
    main = [n for n in notes if n.grace == 0]
    size = Counter(n.context for n in notes)
    big = [c for c, k in size.items() if k >= .07 * len(notes)]
    of = {c: i for i, c in enumerate(big)}
    for n in notes:
        n.voice = of.get(n.context, -1)
    busy = {i: [(m.onset, m.onset + m.length) for m in main if m.voice == i] for i in range(len(big))}
    level = {i: {} for i in range(len(big))}
    for i in level:
        level[i] = float(np.median([m.pitch for m in main if m.voice == i]))
    for n in notes:
        if n.voice < 0:
            a, b = n.onset, n.onset + n.length
            free = [i for i in busy if not any(s < b - 1e-6 and e > a + 1e-6 for s, e in busy[i])]
            near = lambda i: min([abs(m.pitch - n.pitch) + 4 * abs(m.onset - n.onset) for m in main if m.voice == i and abs(m.onset - n.onset) <= 1.5] or [40])
            if free:
                i = min(free, key=near)
                if near(i) < 14:
                    n.voice = i
                    busy[i].append((a, b))
    order = sorted(range(len(big)), key=lambda i: -level[i])
    rank = {i: r for r, i in enumerate(order)}
    for n in notes:
        n.voice = rank.get(n.voice, -1)
    return len(big)


def halves(notes: list[Note]):
    """The repeated parts, (first bar, bar after the last, letter): a bar
    that shows notes shown before is a repeat of that bar."""
    first = {}
    for n in notes:
        first.setdefault(n.origin, n.bar)
    last = max(n.bar for n in notes)
    source = {}
    for b in range(1, last + 1):
        here = [first[n.origin] for n in notes if n.bar == b]
        source[b] = Counter(here).most_common(1)[0][0] if here else source.get(b - 1, 0) + 1
    cuts = [1]
    for b in range(2, last + 1):
        back = source[b] < source[b - 1]
        on = source[b] == b and source[b - 1] < b - 2  # after a repeat: new again
        if (back or on) and b - cuts[-1] >= 4 and last - b >= 3:
            cuts.append(b)
    out, known = [], []
    for a, z in zip(cuts, [*cuts[1:], last + 1]):
        s = source[a]
        k = next((i for i, x in enumerate(known) if abs(x - s) <= 2), None)
        if k is None:
            known.append(s)
            k = len(known) - 1
        out.append((a, z, "ABCDEFG"[k]))
    return out


def without(notes: list[Note], parts, drop: set[int]):
    """The score without some of its repeats, and the parts left."""
    from copy import copy
    start = {}
    for n in notes:
        start[n.bar] = min(start.get(n.bar, 1e9), n.onset - n.position)
    end = max(n.onset + n.length for n in notes)
    begin = lambda b: start.get(b, end) if b in start else min([start[x] for x in start if x >= b] or [end])
    out, left, shift, bars = [], [], 0.0, 0
    for i, (a, z, letter) in enumerate(parts):
        if i in drop:
            shift += begin(z) - begin(a)
            bars += z - a
            continue
        left.append((a - bars, z - bars, letter))
        for n in notes:
            if a <= n.bar < z:
                m = copy(n)
                m.onset, m.bar = n.onset - shift, n.bar - bars
                out.append(m)
    return out, left


def as_played(notes, y, heard):
    """Which repeats were played: the version whose notes were heard (by a
    model that does not know the score), and that leaves the fewest heard
    notes over. Returns notes with times, parts, bar lines, how good."""
    parts = halves(notes)
    repeats = [i for i in range(len(parts)) if i and parts[i][2] == parts[i - 1][2]]
    versions = [set(), set(repeats)] + [{r} for r in repeats if len(repeats) > 1]
    best = None
    for drop in versions:
        some, left = without(notes, parts, drop)
        onsets, times, _, ends = align(some, y, heard)
        at = play(some, onsets, times, ends[1])
        good = check(some, heard)
        value = good["in100"] + good["explained"]
        if best is None or value > best[0]:
            best = (value, some, left, at, good, drop)
    return best[1:]


# --------------------------------------------------------------- alignment
@njit(cache=True)
def _dtw(X, Y, lo, hi, side):
    """Path through the cost 1 - <x, y>, row i only within lo[i]..hi[i];
    `side` is the price of a step that does not go forward in both."""
    n, m = len(X), len(Y)
    width = int((hi - lo).max()) + 1
    D = np.full((n, width), np.inf)
    B = np.zeros((n, width), np.int8)
    for i in range(n):
        for j in range(lo[i], min(hi[i], m - 1) + 1):
            c = 1.0
            for k in range(X.shape[1]):
                c -= X[i, k] * Y[j, k]
            best, arg = np.inf, 0
            if i == 0 and j == 0:
                best = 0.0
            if i == 0 and j > lo[0]:
                v = D[0, j - 1 - lo[0]] + side
                if v < best:
                    best, arg = v, 2
            if i > 0:
                a = j - lo[i - 1]
                if 1 <= a <= hi[i - 1] - lo[i - 1] + 1 and a - 1 < width:
                    v = D[i - 1, a - 1]
                    if v < best:
                        best, arg = v, 0
                if 0 <= a < width and j <= hi[i - 1]:
                    v = D[i - 1, a] + side
                    if v < best:
                        best, arg = v, 1
                if j > lo[i]:
                    v = D[i, j - 1 - lo[i]] + side
                    if v < best:
                        best, arg = v, 2
            D[i, j - lo[i]] = best + c
            B[i, j - lo[i]] = arg
    i, j = n - 1, min(hi[n - 1], m - 1)
    total = D[i, j - lo[i]]
    path = np.zeros((n + m + 2, 2), np.int32)
    k = 0
    while k < n + m + 2:
        j = max(lo[i], min(j, hi[i], m - 1))  # also where no way led here
        path[k, 0], path[k, 1] = i, j
        k += 1
        if i == 0 and j <= lo[0]:
            break
        a = B[i, j - lo[i]]
        if i == 0:
            j -= 1
        elif a == 0:
            i, j = i - 1, j - 1
        elif a == 1 or j <= lo[i]:
            i -= 1
        else:
            j -= 1
    return path[:k][::-1], total / k


class Sound:
    """What the alignment hears: energy per semitone and its attacks."""

    def __init__(self, y):
        import librosa
        C = np.abs(librosa.cqt(y, sr=SR, hop_length=HOP, fmin=librosa.midi_to_hz(33), n_bins=60, bins_per_octave=12, filter_scale=.6))
        C = np.log1p(400 * C / (np.percentile(C, 99.8) + 1e-9))
        self.power = C
        rise = np.maximum(0, C[:, 1:] - C[:, :-1])
        self.rise = np.concatenate([np.zeros((60, 1)), rise], 1)
        self.duration = len(y) / SR


def rows_of(strokes, total):
    """Sound and attacks per semitone and frame, from (start, end, pitch, weight)."""
    T = int(total / FRAME) + 2
    P, R = np.zeros((60, T)), np.zeros((60, T))
    for s, e, p, w in strokes:
        k = int(p) - 33
        if 0 <= k < 60 and s < total:
            a = max(0, int(s / FRAME))
            z = min(T, max(a + 3, int(e / FRAME)))
            P[k, a:z] = np.maximum(P[k, a:z], w * np.exp(-np.arange(z - a) * FRAME / 1.5))
            R[k, a] = max(R[k, a], w)
    return P, R


def features(P, R, blur):
    """Per frame: attacks and sound, per semitone and per pitch class, not
    too sharp in time, equally strong everywhere."""
    from scipy.ndimage import gaussian_filter1d
    def unit(M, floor):
        n = np.linalg.norm(M, axis=0)
        return M / np.maximum(n, floor * (np.percentile(n, 90) + 1e-9))
    def chroma(M):
        out = np.zeros((12, M.shape[1]))
        for k in range(60):
            out[(33 + k) % 12] += M[k]
        return out
    R = gaussian_filter1d(R, blur, axis=1)
    P = gaussian_filter1d(P, blur / 2, axis=1)
    return np.concatenate([.65 * unit(R, .15), .45 * unit(chroma(R), .15), .45 * unit(P, .15), .4 * unit(chroma(P), .15)]).T.astype(np.float64)


def sparse(M, n):
    T = M.shape[0] // n
    return np.ascontiguousarray(M[:T * n].reshape(T, n, M.shape[1]).mean(1))


def align(notes: list[Note], y, heard, k=8, blur=12, side=.12, wide=3.0):
    """(onsets of the score, seconds, (first, last)): when it was played.
    `heard`: notes a model found in the recording (start, end, pitch, loudness)."""
    strong = heard[heard[:, 3] > np.percentile(heard[:, 3], 30)]
    first, last = float(strong[:, 0].min()), float(strong[:, 0].max())
    struck = [n for n in notes if n.grace == 0 and not n.tied]
    q0, q1 = min(n.onset for n in struck), max(n.onset for n in struck)
    tempo = (last - first) / (q1 - q0)
    seconds = lambda q: (q - q0) * tempo
    total = seconds(q1) + 1.0
    written = [(seconds(n.onset) + (0 if n.grace == 0 else -.08), seconds(n.onset + n.length) if n.grace == 0 else seconds(n.onset), n.pitch, 1.0 if n.grace == 0 else .4) for n in notes if not n.tied]
    played = [(s - first, e - first, p, float(np.clip(a / .6, .1, 1))) for s, e, p, a in heard if s >= first - .05]

    Xc, Yc = (sparse(features(*rows_of(r, total), blur), k) for r in (written, played))
    n, m = len(Xc), len(Yc)
    # never more than a tenth of the piece (and 12 s) off an even tempo
    reach = int(max(12, .1 * total) / FRAME / k)
    centre = np.arange(n) * (m - 1) / max(1, n - 1)
    lo, hi = np.clip(centre - reach, 0, m - 1).astype(np.int64), np.clip(centre + reach, 0, m - 1).astype(np.int64)
    path, cost = _dtw(Xc, Yc, lo, hi, side)
    X, Y = (np.ascontiguousarray(features(*rows_of(r, total), 3)) for r in (written, played))
    centre = np.interp(np.arange(len(X)), path[:, 0] * k + k / 2, path[:, 1] * k + k / 2)
    band = int(wide / FRAME)
    lo, hi = np.clip(centre - band, 0, len(Y) - 1).astype(np.int64), np.clip(centre + band, 0, len(Y) - 1).astype(np.int64)
    lo[0], hi[-1] = 0, len(Y) - 1
    lo, hi = np.minimum.accumulate(lo[::-1])[::-1], np.maximum.accumulate(hi)
    fine, _ = _dtw(X, Y, lo, hi, .03)
    frames = defaultdict(list)
    for i, j in fine:
        frames[int(i)].append(int(j))
    onsets = np.array(sorted({n.onset for n in struck}))
    rough = np.array([first + FRAME * float(np.mean(frames.get(min(int(seconds(q) / FRAME), len(X) - 1), [0]))) for q in onsets])
    rough = np.maximum.accumulate(rough)
    return onsets, refine(notes, onsets, rough, Sound(y)), cost, (first, last)


@njit(cache=True)
def _choose(gain, rough, offsets, expected, weight):
    """One offset per onset: much attack, and steady against its neighbours."""
    n, k = gain.shape
    S = np.full((n, k), -1e18)
    B = np.zeros((n, k), np.int32)
    S[0] = gain[0]
    for i in range(1, n):
        for j in range(k):
            for l in range(k):
                step = max(.005, rough[i] + offsets[j] - rough[i - 1] - offsets[l])
                v = S[i - 1, l] - weight * min(3.0, abs(np.log(step / expected[i])))
                if v > S[i, j]:
                    S[i, j], B[i, j] = v, l
            S[i, j] += gain[i, j]
    out = np.zeros(n, np.int32)
    out[-1] = np.argmax(S[-1])
    for i in range(n - 1, 0, -1):
        out[i - 1] = B[i, out[i]]
    return out


def refine(notes, onsets, rough, sound):
    """Onto the attacks of just these pitches, within 0.12 s."""
    struck = defaultdict(list)
    for n in notes:
        if n.grace == 0 and not n.tied and 0 <= n.pitch - 33 < 60:
            struck[n.onset].append(n.pitch - 33)
    offsets = np.arange(-6, 7) * FRAME
    top = np.percentile(sound.rise, 99, axis=1) + 1e-6
    rise = sound.rise / top[:, None]
    gain = np.zeros((len(onsets), len(offsets)))
    for i, (q, t) in enumerate(zip(onsets, rough)):
        for j, o in enumerate(offsets):
            f = int(round((t + o) / FRAME))
            if 0 <= f < rise.shape[1] - 1 and struck[q]:
                gain[i, j] = np.mean([min(1.5, rise[p, f] + .5 * rise[p, f + 1]) for p in struck[q]])
    gain -= .5 * np.abs(offsets)[None]
    # what a steady tempo would have: from the rough times, smoothed
    local = np.gradient(np.interp(np.linspace(onsets[0], onsets[-1], 4 * len(onsets)), onsets, rough), np.linspace(onsets[0], onsets[-1], 4 * len(onsets)))
    from scipy.ndimage import gaussian_filter1d
    local = gaussian_filter1d(local, 24)
    tempo = np.interp(onsets, np.linspace(onsets[0], onsets[-1], len(local)), local)
    expected = np.r_[1, np.maximum(.02, np.diff(onsets) * tempo[1:])]
    pick = _choose(gain, rough, offsets, expected, .35)
    return rough + offsets[pick]


def play(notes, onsets, times, last):
    """Start and end in seconds for every note."""
    q_end = max(n.onset + n.length for n in notes)
    qs, ts = np.r_[onsets, q_end], np.r_[times, times[-1] + max(.5, (q_end - onsets[-1]) * (times[-1] - times[0]) / (onsets[-1] - onsets[0]))]
    if q_end <= onsets[-1]:
        qs, ts = onsets, times
    at = lambda q: float(np.interp(q, qs, ts))
    for n in notes:
        n.start, n.end = at(n.onset), at(n.onset + n.length)
        if n.grace != 0:
            n.start, n.end = n.start + max(-.25, n.grace * 1.2), n.start
    return at


def check(notes, heard):
    """How well the alignment sits, against the notes a model heard in the
    recording: share of the score's notes heard within 50/100 ms, share of
    the (stronger) heard notes that are in the score, median distance."""
    by = defaultdict(list)
    for s, _, p, _ in heard:
        by[int(p)].append(s)
    written = defaultdict(list)
    d = []
    for n in notes:
        if n.grace == 0 and not n.tied:
            d.append(min((abs(n.start - s) for s in by.get(n.pitch, [])), default=9))
        written[n.pitch].append(n.start)
    d = np.array(d)
    strong = heard[heard[:, 3] > np.median(heard[:, 3])]
    e = np.array([min((abs(s - t) for t in written.get(int(p), [])), default=9) for s, _, p, _ in strong])
    found = d[d < .3]
    return {"in50": float((d < .05).mean()), "in100": float((d < .1).mean()), "explained": float((e < .1).mean()), "median": float(np.median(found) * 1000) if len(found) else 0.0}
