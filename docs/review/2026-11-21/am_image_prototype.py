"""Prototype: the audio equivalent of an OM image ("Melodiebild").

Not wired into the app -- a reference for a future worker-audio and its
renderer (see the review, section B). Run it with numpy, scipy, librosa,
matplotlib and soundfile installed:

    python am_image_prototype.py OUT_DIR [audio file]

Without an audio file it synthesises its own test music (reproducible,
free to use): the public-domain "Ode an die Freude" theme over a bass and
a pad, and a free gliding phrase like a sung melisma.

What maps onto what (OM image -> Melodiebild):

    keyframe band (500 px per ~5 s)  ->  melody band: the pitch line (pYIN f0)
                                         as a ribbon over a faint constant-Q
                                         spectrum; width = loudness, colour =
                                         pitch class on the circle of fifths
    thumbnails (5 per keyframe)      ->  harmony glyphs: chroma rosettes, 5 per
                                         column
    slit-scan stripe                 ->  spectral stripe: one spectrum column
                                         per hop -- the slit-scan of sound
    scene cut                        ->  phrase boundary (energy valley/rest)
    keyframe column (break point)    ->  bar column (from the beat tracker):
                                         where a clip may divide over a line
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import librosa
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.colors import hsv_to_rgb  # noqa: E402

SR = 22050
HOP = 256
PAPER = (0.984, 0.973, 0.953)
INK = (0.11, 0.098, 0.09)
COLUMN_PX = 300          # one bar column
MELODY_H = 150           # like the keyframe band
GLYPH_H = 60             # like the thumbnail band (5 glyphs per column)
STRIPE_H = 46            # like the slit-scan stripe
GLYPHS_PER_COLUMN = 5

# ---------------------------------------------------------------- synthesis

NOTE = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}


def midi(name: str) -> float:
    pitch, octave = name[:-1], int(name[-1])
    return 12 * (octave + 1) + NOTE[pitch]


def hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def synth_lead(f0: np.ndarray, amp: np.ndarray) -> np.ndarray:
    phase = 2 * np.pi * np.cumsum(f0) / SR
    out = np.zeros_like(f0)
    for k in range(1, 9):
        out += np.sin(k * phase) / k ** 1.3 * (f0 * k < SR / 2)
    return out * amp


def ode_and_glide() -> np.ndarray:
    q = 0.6  # quarter at 100 bpm
    ode1 = [("E4", 1), ("E4", 1), ("F4", 1), ("G4", 1), ("G4", 1), ("F4", 1), ("E4", 1), ("D4", 1),
            ("C4", 1), ("C4", 1), ("D4", 1), ("E4", 1), ("E4", 1.5), ("D4", 0.5), ("D4", 2)]
    ode2 = ode1[:12] + [("D4", 1.5), ("C4", 0.5), ("C4", 2)]
    middle = [("D4", 1), ("D4", 1), ("E4", 1), ("C4", 1), ("D4", 1), ("E4", 0.5), ("F4", 0.5), ("E4", 1), ("C4", 1),
              ("D4", 1), ("E4", 0.5), ("F4", 0.5), ("E4", 1), ("D4", 1), ("C4", 1), ("D4", 1), ("G3", 2)]
    phrases = [(ode1, ["C3", "G2", "C3", "G2"]), (ode2, ["C3", "G2", "C3", "C3"]), (middle, ["G2", "G2", "G2", "C3"])]
    f0, amp, bass = [], [], []
    for notes, roots in phrases:
        f_line, a_line = [], []
        prev = None
        for name, beats in notes:
            n = int(beats * q * SR)
            m = np.full(n, midi(name))
            if prev is not None:  # legato: a short portamento into the note
                glide = min(n, int(0.04 * SR))
                m[:glide] = np.linspace(prev, midi(name), glide)
            t = np.arange(n) / SR
            vib = 0.25 * np.sin(2 * np.pi * 5.5 * t) * np.clip((t - 0.15) / 0.2, 0, 1)
            f_line.append(m + vib)
            env = np.minimum(1, t / 0.03) * np.exp(-t * 0.6) * np.clip((beats * q - t) / 0.05, 0, 1)
            a_line.append(0.5 * env)
            prev = midi(name)
        phrase_f0, phrase_amp = np.concatenate(f_line), np.concatenate(a_line)
        f0.append(phrase_f0)
        amp.append(phrase_amp)
        b = np.zeros(len(phrase_f0))
        bar = int(4 * q * SR)
        for i, root in enumerate(roots):
            seg = slice(i * bar, min(len(b), (i + 1) * bar))
            t = np.arange(seg.stop - seg.start) / SR
            b[seg] = 0.22 * (np.sin(2 * np.pi * hz(midi(root)) * t) + 0.3 * np.sin(4 * np.pi * hz(midi(root)) * t)) * np.exp(-t * 0.9)
        bass.append(b)
        rest = int(0.7 * SR)
        f0.append(np.full(rest, midi("C4")))
        amp.append(np.zeros(rest))
        bass.append(np.zeros(rest))
    # a free, sung-like melisma: glides and turns, no fixed notes
    n = int(6.5 * SR)
    t = np.arange(n) / SR
    curve = 67 + 5 * np.sin(2 * np.pi * t / 6.5 - 0.6) + 2.2 * np.sin(2 * np.pi * t * 0.9) + 0.35 * np.sin(2 * np.pi * 6 * t)
    f0.append(curve)
    amp.append(0.5 * np.minimum(1, t / 0.2) * np.minimum(1, (6.5 - t) / 0.6) * (0.75 + 0.25 * np.sin(2 * np.pi * t / 3)))
    bass.append(0.12 * np.sin(2 * np.pi * hz(midi("C3")) * t) * np.minimum(1, (6.5 - t)))
    f0_hz = np.array([hz(m) for m in np.concatenate(f0)])
    y = synth_lead(f0_hz, np.concatenate(amp)) + np.concatenate(bass)
    y += 0.003 * np.random.default_rng(7).standard_normal(len(y))
    return (y / np.max(np.abs(y)) * 0.9).astype(np.float32)


# ---------------------------------------------------------------- analysis


@dataclass
class Analysis:
    duration: float
    times: np.ndarray
    f0_midi: np.ndarray       # nan where unvoiced
    rms: np.ndarray           # 0..1
    cqt_db: np.ndarray        # bins x frames, C2.. (36 bins/octave)
    cqt_fmin_midi: float
    chroma: np.ndarray        # 12 x frames
    centroid: np.ndarray      # 0..1
    bars: np.ndarray          # bar start times (s)
    phrases: list[tuple[float, float]]


def analyse(y: np.ndarray) -> Analysis:
    duration = len(y) / SR
    f0, voiced, _ = librosa.pyin(y, fmin=hz(midi("C3")), fmax=hz(midi("C6")), sr=SR, hop_length=HOP)
    f0_midi = fix_octaves(np.where(voiced, librosa.hz_to_midi(np.nan_to_num(f0, nan=1.0)), np.nan))
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    rms = rms / (np.percentile(rms, 98) + 1e-9)
    fmin = librosa.note_to_hz("C2")
    cqt = np.abs(librosa.cqt(y, sr=SR, hop_length=HOP, fmin=fmin, n_bins=36 * 6, bins_per_octave=36))
    cqt_db = librosa.amplitude_to_db(cqt, ref=np.max)
    chroma = librosa.feature.chroma_cqt(C=cqt, bins_per_octave=36, n_chroma=12)
    centroid = librosa.feature.spectral_centroid(y=y, sr=SR, hop_length=HOP)[0]
    centroid = np.clip((np.log2(centroid + 1) - 8) / 4, 0, 1)
    n = min(len(f0_midi), len(rms), cqt_db.shape[1], chroma.shape[1], len(centroid))
    times = librosa.frames_to_time(np.arange(n), sr=SR, hop_length=HOP)
    tempo, beats = librosa.beat.beat_track(y=y, sr=SR, hop_length=HOP, units="time")
    beats = np.asarray(beats)
    bars = beats[::4] if len(beats) >= 8 else np.arange(0, duration, 2.4)
    return Analysis(duration, times, f0_midi[:n], rms[:n], cqt_db[:, :n], float(midi("C2")), chroma[:, :n],
                    centroid[:n], bars, phrase_boundaries(rms[:n], times))


def fix_octaves(f: np.ndarray, window_s=1.5) -> np.ndarray:
    """pYIN's typical slip: a stretch an octave off. Folded back towards
    the running median of the voiced pitch around it."""
    out = f.copy()
    half = int(window_s * SR / HOP)
    for i in np.flatnonzero(~np.isnan(f)):
        around = f[max(0, i - half):i + half]
        med = np.nanmedian(around)
        while out[i] - med > 9:
            out[i] -= 12
        while med - out[i] > 9:
            out[i] += 12
    return out


def phrase_boundaries(rms: np.ndarray, times: np.ndarray, quiet=0.06, min_rest=0.25, min_len=2.0) -> list[tuple[float, float]]:
    """Clips for sound: phrases between rests (energy valleys) -- the
    'cuts' of audio. A real worker would add a novelty curve (Foote) for
    music without rests."""
    smooth = np.convolve(rms, np.ones(9) / 9, mode="same")
    silent = smooth < quiet
    edges, start, in_rest, rest_start = [], 0.0, False, 0.0
    for t, s in zip(times, silent):
        if s and not in_rest:
            in_rest, rest_start = True, t
        elif not s and in_rest:
            in_rest = False
            if t - rest_start >= min_rest and rest_start - start >= min_len:
                edges.append((start, rest_start))
                start = t
    edges.append((start, float(times[-1])))
    return edges


# ---------------------------------------------------------------- rendering

FIFTHS = [0, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10, 5]  # pitch class -> position on the circle of fifths


def pitch_class_color(m: float, sat=0.62, val=0.72) -> tuple[float, float, float]:
    """Colour by pitch class on the chromatic circle, continuous: a glide
    shades gradually, every C has the same colour in every octave."""
    return tuple(hsv_to_rgb(((m % 12) / 12, sat, val)))


def columns_for(a: Analysis, start: float, end: float) -> list[tuple[float, float]]:
    """Bar columns inside a clip -- its possible line-break points."""
    inner = [b for b in a.bars if start + 0.3 < b < end - 0.3]
    cuts = [start, *inner, end]
    return list(zip(cuts[:-1], cuts[1:]))


def render_clip(a: Analysis, start: float, end: float, lo: float, hi: float, out: Path) -> dict:
    cols = columns_for(a, start, end)
    width = COLUMN_PX * len(cols)
    height = MELODY_H + GLYPH_H + STRIPE_H
    fig = plt.figure(figsize=(width / 100, height / 100), dpi=100)
    fig.patch.set_facecolor(PAPER)
    sel = (a.times >= start) & (a.times < end)
    t = a.times[sel]

    # column x-mapping: every column is COLUMN_PX wide, whatever its length
    def x_of(tt):
        tt = np.asarray(tt, dtype=float)
        xs = np.zeros_like(tt)
        for i, (c0, c1) in enumerate(cols):
            inside = (tt >= c0) & (tt <= c1)
            xs[inside] = (i + (tt[inside] - c0) / (c1 - c0)) * COLUMN_PX
        return xs

    # --- melody band: faint constant-Q spectrum, octave guides, the pitch ribbon
    ax = fig.add_axes((0, (GLYPH_H + STRIPE_H) / height, 1, MELODY_H / height))
    ax.set_xlim(0, width)
    ax.set_ylim(lo, hi)
    ax.axis("off")
    ax.set_facecolor(PAPER)
    bins = a.cqt_db.shape[0]
    bin_midi = a.cqt_fmin_midi + np.arange(bins) / 3
    rows = (bin_midi >= lo) & (bin_midi <= hi)
    spec = np.clip((a.cqt_db[rows][:, sel] + 60) / 60, 0, 1) ** 1.6
    xs = x_of(t)
    img = np.ones((spec.shape[0], width, 3)) * PAPER
    col_index = np.clip(np.searchsorted(xs, np.arange(width)), 0, spec.shape[1] - 1)
    ink = np.array([0.45, 0.38, 0.32])
    alpha = spec[:, col_index][..., None] * 0.55
    img = img * (1 - alpha) + ink * alpha
    ax.imshow(img, origin="lower", aspect="auto", extent=(0, width, bin_midi[rows][0], bin_midi[rows][-1]), interpolation="bilinear")
    for c in range(int(math.ceil(lo / 12)) * 12, int(hi) + 1, 12):
        ax.axhline(c, color=INK, alpha=0.12, lw=0.6)
        ax.text(3, c + 0.3, f"C{c // 12 - 1}", fontsize=6, color=INK, alpha=0.45)
    for i in range(1, len(cols)):
        ax.axvline(i * COLUMN_PX, color=INK, alpha=0.18, lw=0.8, ls=(0, (2, 3)))
    f = a.f0_midi[sel]
    loud = a.rms[sel]
    pts = np.column_stack([xs, f])
    segs, widths, colors = [], [], []
    for i in range(len(pts) - 1):
        if np.isnan(f[i]) or np.isnan(f[i + 1]) or abs(f[i + 1] - f[i]) > 3:
            continue
        segs.append(pts[i:i + 2])
        widths.append(1.2 + 6.5 * min(1.0, loud[i]))
        colors.append(pitch_class_color(f[i]))
    ax.add_collection(LineCollection(segs, linewidths=widths, colors=colors, capstyle="round", joinstyle="round"))
    # note heads: where a new stable pitch begins
    rounded = np.where(np.isnan(f), np.nan, np.round(f))
    for i in range(1, len(f)):
        if not np.isnan(rounded[i]) and (np.isnan(rounded[i - 1]) or rounded[i] != rounded[i - 1]):
            ahead = f[i:i + 20]
            if len(ahead) == 20 and not np.isnan(ahead).any() and np.all(np.abs(ahead - rounded[i]) < 0.45):
                ax.plot(xs[i], f[i], "o", ms=3.2, color=INK, alpha=0.75)

    # --- harmony glyphs: chroma rosettes on the circle of fifths, 5 per column
    gx = fig.add_axes((0, STRIPE_H / height, 1, GLYPH_H / height))
    gx.set_xlim(0, width)
    gx.set_ylim(0, GLYPH_H)
    gx.axis("off")
    n_glyph = GLYPHS_PER_COLUMN * len(cols)
    step = COLUMN_PX / GLYPHS_PER_COLUMN
    radius = min(step, GLYPH_H) * 0.42
    for g in range(n_glyph):
        c0, c1 = cols[g // GLYPHS_PER_COLUMN]
        part = g % GLYPHS_PER_COLUMN
        g0 = c0 + (c1 - c0) * part / GLYPHS_PER_COLUMN
        g1 = c0 + (c1 - c0) * (part + 1) / GLYPHS_PER_COLUMN
        w = (a.times >= g0) & (a.times < g1)
        if not w.any():
            continue
        chroma = a.chroma[:, w].mean(axis=1)
        chroma = chroma / (chroma.max() + 1e-9)
        cx, cy = (g + 0.5) * step, GLYPH_H / 2
        gx.add_patch(plt.Circle((cx, cy), radius, fill=False, color=INK, alpha=0.12, lw=0.6))
        for pc in range(12):
            angle = math.pi / 2 - 2 * math.pi * FIFTHS.index(pc) / 12  # rosette on the circle of fifths
            r = radius * (0.15 + 0.85 * chroma[pc] ** 1.5)
            gx.plot([cx, cx + r * math.cos(angle)], [cy, cy + r * math.sin(angle)],
                    color=pitch_class_color(pc), lw=2.2, solid_capstyle="round", alpha=0.35 + 0.65 * chroma[pc])

    # --- spectral stripe: one spectrum column per hop (the slit-scan of sound),
    # coloured by brightness
    sx = fig.add_axes((0, 0, 1, STRIPE_H / height))
    sx.axis("off")
    # max-pooled to the stripe's height (a mean would wash the partials out)
    db = a.cqt_db[:, sel][:, col_index]
    rows_per_px = max(1, db.shape[0] // STRIPE_H)
    usable = (db.shape[0] // rows_per_px) * rows_per_px
    pooled = db[:usable].reshape(-1, rows_per_px, db.shape[1]).max(axis=1)
    stripe = np.clip((pooled + 42) / 42, 0, 1) ** 0.9
    bin_hue = ((a.cqt_fmin_midi + (np.arange(stripe.shape[0]) * rows_per_px + rows_per_px / 2) / 3) % 12) / 12
    hue = np.broadcast_to(bin_hue[:, None], stripe.shape)
    rgb = hsv_to_rgb(np.stack([hue, np.full(stripe.shape, 0.6), np.full(stripe.shape, 0.62)], -1))
    rgb = rgb * stripe[..., None] + np.array(PAPER) * (1 - stripe[..., None])
    sx.imshow(rgb, origin="lower", aspect="auto", interpolation="bilinear")

    fig.savefig(out, dpi=100, facecolor=PAPER)
    plt.close(fig)
    return {"file": out.name, "start_ms": round(start * 1000), "end_ms": round(end * 1000),
            "columns_ms": [[round(c0 * 1000), round(c1 * 1000)] for c0, c1 in cols], "width": width, "height": height}


def render_spiral(a: Analysis, out: Path, size=520, turns=6) -> None:
    """The Atlas card for sound: the melody wound on the roll -- inside
    the track, the line moves outward when the melody rises."""
    fig = plt.figure(figsize=(size / 100, size / 100), dpi=100)
    fig.patch.set_facecolor(PAPER)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(-1.05, 1.05)
    ax.set_ylim(-1.05, 1.05)
    ax.set_aspect("equal")
    ax.axis("off")
    inner, outer = 0.12, 0.98
    band = (outer - inner) / turns * 0.38
    u = a.times / a.duration
    r = inner + (outer - inner) * u
    theta = 2 * np.pi * turns * u
    track = np.column_stack([r * np.sin(theta), r * np.cos(theta)])
    ax.plot(track[:, 0], track[:, 1], color=(0.88, 0.85, 0.81), lw=2.2, solid_capstyle="round")
    valid = ~np.isnan(a.f0_midi)
    lo, hi = np.nanpercentile(a.f0_midi, 2) - 1, np.nanpercentile(a.f0_midi, 98) + 1
    offset = np.where(valid, (np.nan_to_num(a.f0_midi, nan=lo) - lo) / (hi - lo) - 0.5, 0) * 2 * band
    line = np.column_stack([(r + offset) * np.sin(theta), (r + offset) * np.cos(theta)])
    segs, widths, colors = [], [], []
    for i in range(len(line) - 1):
        if valid[i] and valid[i + 1] and abs(a.f0_midi[i + 1] - a.f0_midi[i]) < 3:
            segs.append(line[i:i + 2])
            widths.append(0.8 + 3.2 * min(1.0, a.rms[i]))
            colors.append(pitch_class_color(a.f0_midi[i]))
    ax.add_collection(LineCollection(segs, linewidths=widths, colors=colors, capstyle="round"))
    for s, _ in a.phrases[1:]:
        k = np.searchsorted(a.times, s)
        ax.plot(track[k, 0], track[k, 1], "o", ms=5, color=INK)
    ax.plot(track[0, 0], track[0, 1], "o", ms=5, mfc=PAPER, mec=INK)
    ax.plot(track[-1, 0], track[-1, 1], "o", ms=5, color=INK)
    fig.savefig(out, dpi=100, facecolor=PAPER)
    plt.close(fig)


def render_page(clips: list[dict], out_dir: Path, out: Path, page_w=1240, clip_h=150, gap=18, margin=60) -> None:
    """The reading page: the clips set like words, divided over lines at
    their bar columns -- the same flow the editor uses for OM images."""
    from PIL import Image, ImageDraw

    scale = clip_h / clips[0]["height"]
    pieces = []
    for clip in clips:
        im = Image.open(out_dir / clip["file"]).convert("RGB")
        im = im.resize((round(im.width * scale), clip_h), Image.LANCZOS)
        col_w = COLUMN_PX * scale
        parts = [im.crop((round(i * col_w), 0, round((i + 1) * col_w), clip_h)) for i in range(len(clip["columns_ms"]))]
        pieces.append(parts)
    lines, x, line = [], margin, []
    for parts in pieces:
        for i, part in enumerate(parts):
            needed = part.width + (gap if i == 0 and line else 0)
            if x + needed > page_w - margin and line:
                lines.append(line)
                line, x = [], margin
                needed = part.width
            line.append((part, i == 0, i == len(parts) - 1))
            x += needed
    lines.append(line)
    height = margin * 2 + len(lines) * (clip_h + 26)
    page = Image.new("RGB", (page_w, height), tuple(int(c * 255) for c in PAPER))
    draw = ImageDraw.Draw(page)
    y = margin
    for line in lines:
        x = margin
        for part, first, last in line:
            if first and x > margin:
                x += gap
            page.paste(part, (x, y))
            if not last and part is line[-1][0]:
                draw.line((x + part.width + 2, y + clip_h // 2, x + part.width + 9, y + clip_h // 2), fill=(60, 50, 45), width=2)
            x += part.width
        y += clip_h + 26
    page.save(out)


def main() -> None:
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "am_out")
    out_dir.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 2:
        y, _ = librosa.load(sys.argv[2], sr=SR, mono=True)
    else:
        y = ode_and_glide()
        sf.write(out_dir / "test-music.wav", y, SR)
    a = analyse(y)
    voiced = a.f0_midi[~np.isnan(a.f0_midi)]
    lo, hi = float(np.percentile(voiced, 1) - 3), float(np.percentile(voiced, 99) + 3)
    clips = [render_clip(a, s, e, lo, hi, out_dir / f"melodiebild-{i + 1}.png") for i, (s, e) in enumerate(a.phrases)]
    render_spiral(a, out_dir / "melodie-spirale.png")
    render_page(clips, out_dir, out_dir / "leseseite-audio.png")
    (out_dir / "clips.json").write_text(json.dumps(clips, indent=1))
    print(json.dumps({"duration_s": round(a.duration, 2), "phrases": len(a.phrases), "bars": len(a.bars),
                      "clips": [(c["file"], c["start_ms"], c["end_ms"], len(c["columns_ms"])) for c in clips]}))


if __name__ == "__main__":
    main()
