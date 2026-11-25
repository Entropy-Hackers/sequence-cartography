"""What the notes say: the melody line, and bars that do not skip."""

from __future__ import annotations

import numpy as np
from numba import njit

FRAME = 0.04  # s


@njit(cache=True)
def _viterbi(active, count, pitch, gain, jump, change):
    T, K = active.shape
    score = np.full((T, K), -1e9)
    back = np.full((T, K), -1, np.int32)
    for k in range(count[0]):
        score[0, k] = gain[0, k]
    for t in range(1, T):
        for k in range(count[t]):
            best, arg = -1e9, -1
            for j in range(count[t - 1]):
                s = score[t - 1, j]
                if active[t - 1, j] != active[t, k]:
                    a, b = pitch[t - 1, j], pitch[t, k]
                    if a > 0 and b > 0:
                        s -= change + jump * min(abs(a - b), 14.0)
                    else:
                        s -= change
                if s > best:
                    best, arg = s, j
            score[t, k] = best + gain[t, k]
            back[t, k] = arg
    path = np.zeros(T, np.int32)
    path[-1] = np.argmax(score[-1, :count[-1]])
    for t in range(T - 1, 0, -1):
        path[t - 1] = back[t, path[t]]
    return path


def melody(notes: np.ndarray, duration: float, height: float = 0.013, rest: float | None = None, clean: bool = True) -> np.ndarray:
    """Pitch of the melody every FRAME seconds (nan: none): among the notes
    that sound, the loud and high ones, without jumping about."""
    T = int(duration / FRAME) + 1
    middle = float(np.median(notes[:, 2]))
    if rest is None:  # a soft recording has its melody too
        rest = .62 * float(np.percentile(notes[:, 3], 50))
    lists = [[] for _ in range(T)]
    for i, (s, e, p, a) in enumerate(notes):
        for t in range(int(s / FRAME), min(T, max(int(s / FRAME) + 1, int(e / FRAME)))):
            age = t * FRAME - s
            lists[t].append((i, p, a * (0.75 + 0.25 * np.exp(-age / .6)) + height * float(np.clip(p - middle, -12, 24))))
    K = min(24, max(len(x) for x in lists) + 1)
    active, pitch, gain = np.full((T, K), -1, np.int32), np.zeros((T, K)), np.zeros((T, K))
    count = np.ones(T, np.int32)
    for t, x in enumerate(lists):
        x = sorted(x, key=lambda v: -v[2])[:K - 1]
        gain[t, 0] = rest
        for k, (i, p, g) in enumerate(x, 1):
            active[t, k], pitch[t, k], gain[t, k] = i, p, g
        count[t] = len(x) + 1
    path = _viterbi(active, count, pitch, gain, 0.05, 0.12)
    out = pitch[np.arange(T), path]
    out = np.where(out > 0, out, np.nan)
    return stay(out) if clean else out


def line(notes: np.ndarray, duration: float, height: float, rest: float, jump: float = .05) -> np.ndarray:
    """One voice as rows of `notes` (index, start, end, pitch, loudness), in
    time: among the notes that sound the loud ones, high (height > 0) or low
    (height < 0), without jumping about."""
    T = int(duration / FRAME) + 1
    if len(notes) == 0:
        return np.zeros((0, 5))
    middle = float(np.median(notes[:, 2]))
    lists = [[] for _ in range(T)]
    for i, (s, e, p, a) in enumerate(notes):
        for t in range(int(s / FRAME), min(T, max(int(s / FRAME) + 1, int(e / FRAME)))):
            age = t * FRAME - s
            lists[t].append((i, p, a * (0.75 + 0.25 * np.exp(-age / .6)) + height * float(np.clip(p - middle, -24, 24))))
    K = min(24, max(len(x) for x in lists) + 1)
    active, pitch, gain = np.full((T, K), -1, np.int32), np.zeros((T, K)), np.zeros((T, K))
    count = np.ones(T, np.int32)
    for t, x in enumerate(lists):
        x = sorted(x, key=lambda v: -v[2])[:K - 1]
        gain[t, 0] = rest
        for k, (i, p, g) in enumerate(x, 1):
            active[t, k], pitch[t, k], gain[t, k] = i, p, g
        count[t] = len(x) + 1
    path = _viterbi(active, count, pitch, gain, jump, 0.12)
    ids = active[np.arange(T), path]
    out = []
    edges = np.r_[0, np.flatnonzero(np.diff(ids)) + 1, T]
    for a, b in zip(edges[:-1], edges[1:]):
        i = ids[a]
        if i >= 0 and (b - a) * FRAME >= .07:
            s, e, p, v = notes[i]
            out.append((i, max(s, a * FRAME), max(s + .06, min(e, b * FRAME)), p, v))
    return np.array(out).reshape(-1, 5)


def stay(m: np.ndarray, reach=4.0, far=9.0, short=1.6) -> np.ndarray:
    """Without the short stretches far below (or above) the line around
    them: there another voice was taken for the melody."""
    out = m.copy()
    half = int(reach / FRAME)
    ok = ~np.isnan(m)
    edges = np.flatnonzero(np.diff(ok.astype(int)) != 0) + 1
    runs = []
    for run in np.split(np.arange(len(m)), edges):
        if len(run) and ok[run[0]]:  # also where it leaps
            runs.extend(np.split(run, np.flatnonzero(np.abs(np.diff(m[run])) >= far - 2) + 1))
    for run in runs:
        around = m[max(0, run[0] - half):run[-1] + half]
        around = around[~np.isnan(around)]
        if len(run) * FRAME < short and len(around) > 10:
            off = float(np.median(m[run]) - np.percentile(around, 60))
            if off < -far or off > 1.6 * far:
                out[run] = np.nan
    return out


def bars(beats: np.ndarray, downbeats: np.ndarray) -> tuple[np.ndarray, int]:
    """Bar starts as indices into `beats`, and the metre: the number of
    beats per bar (2, 3, 4) that explains the downbeats heard with the
    fewest slips."""
    n = len(beats)
    if n < 8 or len(downbeats) < 4:
        return np.arange(0, n, 4), 4
    heard = np.zeros(n)
    for d in downbeats:
        i = int(np.argmin(np.abs(beats - d)))
        if abs(beats[i] - d) < .12:
            heard[i] = 1
    best = None
    for m in (2, 3, 4, 6):
        score = np.zeros((n, m))
        back = np.zeros((n, m), int)
        for i in range(n):
            for ph in range(m):
                # how likely to hear (or not) a downbeat there
                gain = np.log((.8 if ph == 0 else .12) if heard[i] else (.2 if ph == 0 else .88))
                if i == 0:
                    score[i, ph] = gain
                    continue
                stay = score[i - 1, (ph - 1) % m]
                slip = score[i - 1].max() - 6.0
                back[i, ph] = (ph - 1) % m if stay >= slip else int(score[i - 1].argmax())
                score[i, ph] = max(stay, slip) + gain
        total = score[-1].max() / n
        if best is None or total > best[0]:
            ph = int(score[-1].argmax())
            phases = np.zeros(n, int)
            for i in range(n - 1, -1, -1):
                phases[i] = ph
                ph = back[i, ph]
            best = (total, m, np.flatnonzero(phases == 0))
    return best[2], best[1]
