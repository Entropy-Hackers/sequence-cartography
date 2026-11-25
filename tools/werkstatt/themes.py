"""Themes: which stretches of a piece are the same music again --
"A B A C A". Knows nothing about the piece; compares it with itself, in
all twelve keys, so a theme that comes back transposed is found too.

After Müller, Jiang and Grosche (2013): of all stretches, the one that,
with its repetitions, explains most of the piece is theme A. What it
covers is taken out, the best of the rest is B, and so on. What never
comes back gets no letter.
"""

from __future__ import annotations

import numpy as np
from numba import njit, prange
from scipy.ndimage import uniform_filter

TARGET_STEP = 0.5  # s


def grid(beats: np.ndarray, duration: float) -> np.ndarray:
    """Step boundaries: the beats, divided or joined to steps of about half
    a second, and continued to both ends."""
    if len(beats) < 8:
        return np.arange(0, duration + TARGET_STEP, TARGET_STEP)
    period = float(np.median(np.diff(beats)))
    if period > 1.4 * TARGET_STEP:
        parts = int(round(period / TARGET_STEP))
        b = np.concatenate([np.linspace(x, y, parts, endpoint=False) for x, y in zip(beats[:-1], beats[1:])] + [beats[-1:]])
    else:
        b = beats
    period = float(np.median(np.diff(b)))
    out = [b[0]]
    for x in b[1:]:  # holes (a pause, beats not found) are filled evenly
        n = max(1, int(round((x - out[-1]) / period)))
        out.extend(np.linspace(out[-1], x, n + 1)[1:])
    b = np.array(out)
    before = np.arange(b[0] - period, -period / 2, -period)[::-1]
    after = np.arange(b[-1] + period, duration + period / 2, period)
    return np.unique(np.concatenate([before, b, after]).clip(0, duration))


def features(notes, melody, frame, onset, fps, steps):
    """Per step: pitch classes of all notes, of the melody, and the rhythm."""
    n = len(steps) - 1
    A, M, R = np.zeros((n, 12)), np.zeros((n, 12)), np.zeros((n, 4))
    for s, e, p, a in notes:
        i = max(0, int(np.searchsorted(steps, s, "right")) - 1)
        while i < n and steps[i] < e:
            A[i, int(p) % 12] += a * max(0, min(e, steps[i + 1]) - max(s, steps[i]))
            i += 1
    t = np.arange(len(melody)) * frame
    which = np.clip(np.searchsorted(steps, t, "right") - 1, 0, n - 1)
    for i, p in zip(which, melody):
        if not np.isnan(p):
            M[i, int(p) % 12] += 1
    on = onset / (np.percentile(onset, 99) + 1e-9)
    for i in range(n):
        edges = np.linspace(steps[i] * fps, steps[i + 1] * fps, 5).astype(int)
        R[i] = [on[a:max(a + 1, b)].max() if a < len(on) else 0 for a, b in zip(edges[:-1], edges[1:])]

    def unit(X):
        X = np.log1p(8 * X / (np.percentile(X.max(1), 90) + 1e-9))
        X = X - X.mean(1, keepdims=True)
        return X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-6)

    return unit(A), unit(M), np.clip(R, 0, 1)


def similarity(A, M, R, length):
    """Likeness of every two steps in the best key, and that key. Smoothed
    along the diagonals, and against its surroundings: harmony that just
    stays the same is no theme."""
    n = len(A)
    rhythm = 1 - np.abs(R[:, None] - R[None]).mean(-1)
    best = np.full((n, n), -9.0)
    key = np.zeros((n, n), np.int8)
    for shift in range(12):
        s = .45 * (A @ np.roll(A, shift, 1).T) + .4 * (M @ np.roll(M, shift, 1).T) + .15 * rhythm
        s = diagonal(s, length) - (.05 if shift else 0)
        better = s > best
        best[better], key[better] = s[better], shift
    return best - .6 * uniform_filter(best, 4 * length + 1, mode="nearest"), key


def diagonal(S, length):
    n = len(S)
    pad = np.pad(S, length)
    out = np.full((n, n), -9.0)
    for slow in (0, 1, -1):  # same tempo, a little slower, a little faster
        for sign in (1, -1):
            acc = np.zeros((n, n))
            for k in range(length):
                i = length + sign * k
                j = length + sign * (k + slow * (k // 6))
                if not 0 <= j <= 2 * length:
                    j = min(max(j, 0), 2 * length)
                acc += pad[i:i + n, j:j + n]
            out = np.maximum(out, acc / length)
    return out


@njit(cache=True)
def _family(S, a, M, penalty_free):
    """Best score of a family of paths over the columns a..a+M (Müller)."""
    N = S.shape[0]
    D = np.full((N + 1, M + 1), -1e9)
    D[0, 0] = 0.0
    for n in range(1, N + 1):
        D[n, 0] = max(D[n - 1, 0], D[n - 1, M])
        D[n, 1] = D[n, 0] + S[n - 1, a] if M >= 1 else -1e9
        for m in range(2, M + 1):
            b = D[n - 1, m - 1]
            if n >= 2 and D[n - 2, m - 1] > b:
                b = D[n - 2, m - 1]
            if D[n - 1, m - 2] > b and m - 2 >= 1:
                b = D[n - 1, m - 2]
            D[n, m] = b + S[n - 1, a + m - 1]
    return D


@njit(cache=True, parallel=True)
def _scores(S, starts, M):
    out = np.zeros(len(starts))
    N = S.shape[0]
    for i in prange(len(starts)):
        D = _family(S, starts[i], M, 0)
        out[i] = max(D[N, 0], D[N, M])
    return out


def _paths(S, a, M):
    D = _family(S, a, M, 0)
    n, m = S.shape[0], 0
    if D[n, M] > D[n, 0]:
        m = M
    paths, cur = [], []
    while n > 0:
        if m == 0:
            m = M if D[n - 1, M] > D[n - 1, 0] else 0
            n -= 1
            continue
        cur.append((n - 1, m - 1))
        if m == 1:
            paths.append(cur[::-1])
            cur = []
            m = 0  # the elevator of the same row; next loop goes up
            # D[n,1] came from D[n,0]; D[n,0] from the row above
            continue
        options = [(D[n - 1, m - 1], 1, 1)]
        if n >= 2:
            options.append((D[n - 2, m - 1], 2, 1))
        if m - 2 >= 1:
            options.append((D[n - 1, m - 2], 1, 2))
        _, dn, dm = max(options)
        n, m = n - dn, m - dm
    return paths[::-1]


def find(notes, melody, frame, onset, fps, beats, duration, bars=None, shortest=8.0, longest=40.0, keep=.12, most=8):
    steps = grid(np.asarray(beats, float), duration)
    A, M, R = features(notes, melody, frame, onset, fps, steps)
    period = float(np.median(np.diff(steps)))
    E, key = similarity(A, M, R, max(6, int(round(5 / period))))
    n = len(E)
    # only clear likeness counts; everything else costs
    t = np.quantile(E, 1 - keep)
    top = np.quantile(E, .999)
    S = np.where(E >= t, (E - t) / (top - t + 1e-9), -.7).clip(-.7, 1)
    for i in range(n):  # a moment is itself, and nothing else near it
        S[i, max(0, i - 6):i + 7] = -.7
        S[i, i] = 1
    longest = min(longest, duration / 3)
    lengths = np.unique(np.geomspace(max(6, shortest / period), max(8, longest / period), 12).astype(int))
    free = np.ones(n, bool)
    themes = []
    while len(themes) < most:
        best = (0, None)
        for L in lengths:
            starts = np.array([a for a in range(0, n - L + 1) if free[a:a + L].all()])
            if len(starts) == 0:
                continue
            score = _scores(S, starts, L)
            # score per step beyond the stretch itself, and how much is covered
            order = np.argsort(-score)[:6]
            for k in order:
                paths = [p for p in _paths(S, int(starts[k]), L) if free[p[0][0]:p[-1][0] + 1].mean() > .9]
                # hardly alike, compared with its best repetition: not one
                value = [float(np.mean([S[i, starts[k] + j] for i, j in p])) for p in paths]
                others = sorted(value)[:-1]
                # (a long stretch across a boundary has many halves to be like)
                least = .6 if L > .2 * n else .45
                paths = [p for p, v in zip(paths, value) if others and v >= max(.15, least * others[-1])]
                rows = sum(p[-1][0] - p[0][0] + 1 for p in paths)
                cells = sum(len(p) for p in paths)
                total = sum(S[i, starts[k] + j] for p in paths for i, j in p)
                if len(paths) < 2:
                    continue
                sharp = max(0, (total - L) / (cells - L + 1e-9))
                cover = (rows - L) / n
                fit = 2 * sharp * cover / (sharp + cover + 1e-9)
                if fit > best[0]:
                    best = (fit, (int(starts[k]), L, paths, sharp))
        if best[1] is None or best[0] < .02:
            break
        a, L, paths, sharp = best[1]
        found = []
        for p in paths:
            i0, i1 = p[0][0], p[-1][0] + 1
            shifts = [int(key[i, a + j]) for i, j in p]
            value = float(np.mean([S[i, a + j] for i, j in p]))
            free[i0:i1] = False
            if value < .15:  # hardly alike
                continue
            found.append((i0, i1, int(np.bincount(shifts, minlength=12).argmax()) if i0 != a else 0, value))
        if len(found) < 2:
            continue
        themes.append({"fit": best[0], "sharp": sharp, "found": found, "length": L * period})
    # letters in the order the piece brings them
    themes.sort(key=lambda th: min(f[0] for f in th["found"]))
    sections = []
    for k, th in enumerate(themes):
        for i0, i1, shift, value in th["found"]:
            sections.append({"start": float(steps[i0]), "end": float(steps[min(i1, n)]), "theme": k, "shift": shift, "sure": value})
    sections.sort(key=lambda s: s["start"])
    return {"sections": sections, "themes": themes, "S": S, "E": E, "steps": steps}
