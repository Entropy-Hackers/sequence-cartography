"""How loud it is, without what the mastering did to it.

Measured as broadcasters do (ITU-R BS.1770, EBU R 128): K-weighted, so it
does not depend on how high the recording was turned up.

Compression ("loudness war") makes loud and soft alike. How much was done
cannot be read off the recording: we tried brightness against level (who plays
louder sounds brighter, a compressor leaves the brightness alone), but that
relation differs too much between recordings. It shows, though, in the
distance from peak to loudness (PLR) and in clipped samples; both are measured
so that a squeezed recording is at least named.
"""

from __future__ import annotations

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import lfilter

HOP = 0.1  # s


def k_weighted(y, sr):
    """BS.1770: a high shelf (the head) and a high-pass."""
    G, Q, fc = 3.999843853973347, .7071752369554196, 1681.974450955533
    K = np.tan(np.pi * fc / sr)
    Vh = 10 ** (G / 20)
    Vb = Vh ** .4996667741545416
    a0 = 1 + K / Q + K * K
    y = lfilter(np.array([Vh + Vb * K / Q + K * K, 2 * (K * K - Vh), Vh - Vb * K / Q + K * K]) / a0, [1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0], y)
    Q, fc = .5003270373238773, 38.13547087602444
    K = np.tan(np.pi * fc / sr)
    a0 = 1 + K / Q + K * K
    return lfilter([1, -2, 1], [1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0], y)


def powers(x, sr, window):
    n = int(HOP * sr)
    p = np.add.reduceat(x ** 2, np.arange(0, len(x), n)) / n
    return uniform_filter1d(p, max(1, int(round(window / HOP))))


def lufs(p):
    return -.691 + 10 * np.log10(np.maximum(p, 1e-10))


def measure(y, sr):
    """Momentary (0.4 s) and short-term (3 s) loudness every HOP, integrated
    loudness, range (LRA), peak to loudness, share of clipped samples."""
    x = k_weighted(y, sr)
    m, s = lufs(powers(x, sr, .4)), lufs(powers(x, sr, 3.0))
    gate = m > -70
    rel = lufs(np.mean(10 ** ((m[gate] + .691) / 10))) - 10
    use = gate & (m > rel)
    integrated = float(lufs(np.mean(10 ** ((m[use] + .691) / 10))))
    g = s[s > -70]
    g = g[g > lufs(np.mean(10 ** ((g + .691) / 10))) - 20]
    lra = float(np.percentile(g, 95) - np.percentile(g, 10))
    top = np.abs(y).max()
    return {"momentary": m, "short": s, "integrated": integrated, "lra": lra, "plr": float(20 * np.log10(top + 1e-9) - integrated), "clipped": float(np.mean(np.abs(y) > .995 * top))}

