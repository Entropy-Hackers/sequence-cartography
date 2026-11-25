"""Key and chord over time.

Key: a hidden Markov model over the 24 major and minor keys, as in Nápoles
López et al. (2019, "Key-finding based on a hidden Markov model and key
profiles", the method of `justkeydding`). How often each pitch class is heard
speaks for a key (profiles by Albrecht & Shanahan 2013, learned from classical
music); changing to a distant key costs more than to a near one.
Chords: the same over 60 chords, beat by beat, within the key.
"""

from __future__ import annotations

import numpy as np

MAJOR = np.array([.238, .006, .111, .006, .137, .094, .016, .214, .009, .080, .008, .081])
MINOR = np.array([.220, .006, .104, .123, .019, .103, .012, .214, .062, .022, .061, .052])
DUR = ["C", "Des", "D", "Es", "E", "F", "Fis", "G", "As", "A", "B", "H"]
MOLL = ["c", "cis", "d", "es", "e", "f", "fis", "g", "gis", "a", "b", "h"]
FIFTHS = [(pc * 7) % 12 for pc in range(12)]
PROFILES = np.array([np.roll(p, t) for p in (MAJOR, MINOR) for t in range(12)])
CHORDS = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10), "dim": (0, 3, 6)}
CHORD_LIST = [(t, q) for q in CHORDS for t in range(12)]


def name(key: int) -> str:
    return f"{DUR[key]}-Dur" if key < 12 else f"{MOLL[key - 12]}-Moll"


def chord_name(i: int) -> str:
    t, q = CHORD_LIST[i]
    return MOLL[t] + {"m": "", "m7": "7", "dim": "°"}[q] if q in ("m", "m7", "dim") else DUR[t] + q


def place(key: int) -> tuple[int, bool]:
    """Place on the circle of fifths (C = 0), and whether major: a minor
    key stands with the major key of the same signature."""
    return (FIFTHS[key], True) if key < 12 else (FIFTHS[(key - 12 + 3) % 12], False)


def far(a: int, b: int) -> float:
    """Steps on the circle; parallel and relative keys are near."""
    if a == b:
        return 0.0
    (pa, ma), (pb, mb) = place(a), place(b)
    d = abs(pa - pb)
    d = min(d, 12 - d)
    if ma != mb:
        return 1.0 if d == 0 or a % 12 == b % 12 else d + .5
    return float(d)


FAR = np.array([[far(a, b) for b in range(24)] for a in range(24)])


def viterbi(gain, change):
    n, k = gain.shape
    s = gain[0].copy()
    back = np.zeros((n, k), int)
    for i in range(1, n):
        m = s[:, None] - change
        back[i] = m.argmax(0)
        s = m.max(0) + gain[i]
    out = np.zeros(n, int)
    out[-1] = s.argmax()
    for i in range(n - 1, 0, -1):
        out[i - 1] = back[i, out[i]]
    return out


def gains(pcs: np.ndarray, weight: float = 1.0, floor: float = .012) -> np.ndarray:
    """How much every row speaks for each of the 24 keys."""
    p = pcs / (pcs.sum(1, keepdims=True) + 1e-9)
    p[pcs.sum(1) < .02 * np.median(pcs.sum(1))] = 0
    logs = np.log(PROFILES + floor)
    return weight * p @ (logs - logs.mean(1, keepdims=True)).T


def keys(pcs: np.ndarray, weight: float = 1.0, stay: float = 7.0, step: float = 1.4):
    """Key per row of `pcs` (how much each pitch class sounds, one row per
    second or so). Returns (key per row, sureness 0..1 per row)."""
    gain = gains(pcs, weight)
    change = np.where(np.eye(24, dtype=bool), 0, stay + step * FAR)
    path = viterbi(gain, change)
    # how far ahead of the next best, around here
    k = np.ones(9) / 9
    g = np.array([np.convolve(gain[:, j], k, "same") for j in range(24)]).T
    best = g[np.arange(len(g)), path]
    g2 = g.copy()
    g2[np.arange(len(g)), path] = -9
    return path, np.clip((best - g2.max(1)) / .25 + .3, 0, 1)


def chords(pcs: np.ndarray, key: np.ndarray, stay: float = .28):
    """Chord per row (one row per beat)."""
    p = pcs / (np.linalg.norm(pcs, axis=1, keepdims=True) + 1e-9)
    T = np.zeros((len(CHORD_LIST), 12))
    for i, (t, q) in enumerate(CHORD_LIST):
        for j, o in enumerate(CHORDS[q]):
            T[i, (t + o) % 12] = (1, .9, .95, .6)[j]
    T /= np.linalg.norm(T, axis=1, keepdims=True)
    gain = p @ T.T
    for i in range(len(p)):
        tonic, major = key[i] % 12, key[i] < 12
        scale = {(tonic + s) % 12 for s in ((0, 2, 4, 5, 7, 9, 11) if major else (0, 2, 3, 5, 7, 8, 10, 11))}
        out = np.array([sum((t + o) % 12 not in scale for o in CHORDS[q]) for t, q in CHORD_LIST])
        gain[i] -= .05 * out
    simple = np.array([0 if q in ("", "m") else .04 for _, q in CHORD_LIST])
    return viterbi(gain - simple, np.where(np.eye(len(CHORD_LIST), dtype=bool), 0, stay))


def segments(path, step, duration, shortest=0.0):
    """Runs of the same key: (start, end, key)."""
    out = []
    edges = np.r_[0, np.flatnonzero(np.diff(path)) + 1, len(path)]
    for a, b in zip(edges[:-1], edges[1:]):
        out.append([a * step, min(duration, b * step), int(path[a])])
    if out:
        out[-1][1] = duration
    return out


def main_key(pcs):
    p = pcs.sum(0)
    c = [np.corrcoef(p, q)[0, 1] for q in PROFILES]
    return int(np.argmax(c))
