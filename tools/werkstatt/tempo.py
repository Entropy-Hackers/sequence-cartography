"""Tempo over time, from what was heard.

The beats a model hears jump between half and double, and where it hears none
(a fermata, a roll) there is no tempo at all. So: which periods the attacks
have (autocorrelation, every half second), one path through them that does
not jump, and the heard beats only to make it precise.
"""

from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter

STEP = 0.5
BPM = np.exp(np.linspace(np.log(28), np.log(300), 130))
OCT = np.log2(BPM)


def periods(rise, fps, window=8.0):
    """How much every tempo fits the attacks: rows of STEP s."""
    n = int(window * fps)
    e = np.maximum(0, rise - gaussian_filter1d(rise, .25 * fps))
    e = e / (gaussian_filter1d(e, 4 * fps) + .3 * e.mean() + 1e-9)
    e = np.pad(e, n // 2)
    lags = 60 / BPM * fps
    out, clear = [], []
    for c in range(0, len(rise), int(round(STEP * fps))):
        w = e[c:c + n] * np.hanning(n)
        f = np.fft.rfft(w - w.mean(), 2 * n)
        ac = np.fft.irfft(f * np.conj(f))[:n]
        ac = ac / (ac[0] + 1e-9) / np.maximum(.25, 1 - np.arange(n) / n)
        at = lambda l: np.interp(l, np.arange(n), ac)
        s = at(lags) + .6 * at(2 * lags) * (2 * lags < .6 * n) + .35 * at(3 * lags) * (3 * lags < .6 * n)
        out.append(s)
        clear.append(ac[int(.18 * fps):int(1.6 * fps)].max())
    return np.array(out), np.array(clear)


def path(gain, cost=26.0, most=8.0):
    """One tempo per row: much support, small steps; a real change (a new
    section) costs `most`, not more."""
    d = OCT[:, None] - OCT[None]
    change = np.minimum(cost * d ** 2, most)
    s, back = gain[0].copy(), np.zeros(gain.shape, int)
    for i in range(1, len(gain)):
        m = s[:, None] - change
        back[i] = m.argmax(0)
        s = m.max(0) + gain[i]
    out = np.zeros(len(gain), int)
    out[-1] = s.argmax()
    for i in range(len(gain) - 1, 0, -1):
        out[i - 1] = back[i, out[i]]
    return out


def level(bpm):
    """Where it goes to half, double or three times within a few seconds,
    the beat counted has changed, not the tempo: rather stay with the one
    before -- but not far from the tempo of the piece for long."""
    o = median_filter(np.log2(bpm), 5, mode="nearest")
    home = np.median(o)
    shifts = np.array([0.0, 1.0, -1.0, np.log2(3), -np.log2(3)])
    v = o[:, None] + shifts
    keep = .02 * np.abs(v - home) + 1.0 * ((v < np.log2(38)) | (v > np.log2(270)))
    s, back = keep[0].copy() + (shifts != 0) * .5, np.zeros(v.shape, int)
    for i in range(1, len(o)):
        m = s[:, None] + 3.0 * np.abs(v[i][None] - v[i - 1][:, None])
        back[i] = m.argmin(0)
        s = m.min(0) + keep[i]
    k = np.zeros(len(o), int)
    k[-1] = s.argmin()
    for i in range(len(o) - 1, 0, -1):
        k[i - 1] = back[i, k[i]]
    return bpm * np.exp2(shifts[k])


def track(rise, fps, beats, duration):
    """(times, bpm or nan where there is no pulse)."""
    gain, clear = periods(rise, fps)
    t = np.arange(len(gain)) * STEP
    gain = gain - gain.mean(1, keepdims=True)
    gain -= .10 * np.clip(np.abs(OCT - np.log2(95)) - .55, 0, None) ** 2 * 4  # what one would tap
    iv = np.diff(beats) if len(beats) > 3 else np.array([])
    mid = (beats[:-1] + beats[1:]) / 2 if len(iv) else np.array([])
    for i, x in enumerate(t):
        near = iv[np.abs(mid - x) < 3.5]
        if len(near) > 3:
            c = np.log2(60 / np.median(near))
            even = np.exp(-2.5 * np.std(np.log(near)))
            gain[i] += .55 * even * np.exp(-((OCT - c) / .06) ** 2) + .18 * even * (np.exp(-((OCT - c - 1) / .06) ** 2) + np.exp(-((OCT - c + 1) / .06) ** 2))
    bpm = level(BPM[path(gain)])
    # made precise by the beats that agree (or are its half or double)
    fine = np.full(len(t), np.nan)
    for i, x in enumerate(t):
        ok = np.abs(mid - x) < 2.2
        near = 60 / iv[ok] if ok.any() else np.array([])
        votes = []
        for v in near:
            for k in (1, 2, .5, 3, 1 / 3, 1.5, 2 / 3):
                if abs(np.log2(v * k / bpm[i])) < .16:
                    votes.append(v * k)
                    break
        if len(votes) >= 2:
            fine[i] = np.median(votes)
    fine = np.where(np.isnan(fine), bpm, fine)
    fine = np.exp(gaussian_filter1d(np.log(median_filter(fine, 5, mode="nearest")), 1.6, mode="nearest"))
    heard = np.array([np.any(np.abs(beats - x) < 2.0) if len(beats) else False for x in t])
    silent = gaussian_filter1d(clear, 2.0) < .12
    gone = median_filter((silent & ~heard) | (~heard & (gaussian_filter1d(clear, 2.0) < .3)), 5)
    return t, np.where(gone | (t > duration), np.nan, fine)
