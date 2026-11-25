"""Music for the workshop: one piece = one or more recordings (movements).

Bands of a word, from top to bottom:

    thema    which theme this is (A, B, ...) and which instrument leads
    key      melody line over all notes | notes | sound
    rhythmus attacks: treble upwards, bass downwards; dots = beats
    glyph    one clock per bar: where in the bar the attacks fall | harmony
    strip    spectrum per moment
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, median_filter

import listen
import melody as mel
import themes
from pictures import FIFTHS, GRID, INK, MUTED, ORANGE, BLUE, PAPER, TRACK, Canvas, fifths_color, fit, rgb, spiral_of, text_on

SR, HOP, BINS_OCT = 22050, 512, 36
FPS = SR / HOP
PX = 74  # per second
BANDS = [("thema", "Thema und Instrument", 34, [("band", "Band")]),
         ("key", "Schlüsselbild", 150, [("melodie", "Melodielinie"), ("noten", "Alle Noten"), ("klang", "Klangbild")]),
         ("rhythmus", "Rhythmus", 64, [("puls", "Anschläge")]),
         ("glyph", "Kleine Bilder", 60, [("uhr", "Rhythmus-Uhr je Takt"), ("rosette", "Harmonie-Rosette")]),
         ("strip", "Streifen", 40, [("spektrum", "Spektrum")])]
H = {b[0]: b[2] for b in BANDS}
# in this fixed order, always with the letter beside them
THEME_COLORS = [rgb(c) for c in ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")]
FREE = rgb("#b9afa2")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
HUE12 = np.array([fifths_color(FIFTHS[pc]) for pc in range(12)])

# what AudioSet calls it -> what we call it. It knows neither oboe nor bassoon.
FAMILIES = [("Flöte", ["Flute"]), ("Klarinette", ["Clarinet"]), ("Holzbläser", ["Wind instrument, woodwind instrument"]),
            ("Horn", ["French horn"]), ("Trompete, Posaune", ["Trumpet", "Trombone"]), ("Geige", ["Violin, fiddle"]),
            ("Tiefe Streicher", ["Cello", "Double bass"]), ("Zupfen", ["Pizzicato"]), ("Harfe", ["Harp"]),
            ("Klavier", ["Piano"]), ("Cembalo", ["Harpsichord"]), ("Pauke", ["Timpani"])]
STRINGS = {"Geige", "Tiefe Streicher"}
WINDS = {"Flöte", "Klarinette", "Holzbläser", "Horn", "Trompete, Posaune"}
BRASS = {"Horn", "Trompete, Posaune"}


class Recording:
    def __init__(self, path: Path, shortest=10.0, longest=40.0):
        import librosa
        self.path = path
        self.y, _ = librosa.load(path, sr=SR, mono=True)
        self.duration = len(self.y) / SR
        heard = listen.listen(path)
        self.notes, self.beats = heard["notes"], heard["beats"]
        S = np.abs(librosa.stft(self.y, n_fft=2048, hop_length=HOP))
        logmel = librosa.power_to_db(librosa.feature.melspectrogram(S=S ** 2, sr=SR, n_mels=96, fmax=8000))
        split = int(np.argmin(np.abs(librosa.mel_frequencies(96, fmax=8000) - 300)))
        self.onset = librosa.onset.onset_strength(S=logmel, sr=SR, hop_length=HOP)
        self.treble = librosa.onset.onset_strength(S=logmel[split:], sr=SR, hop_length=HOP)
        self.bass = librosa.onset.onset_strength(S=logmel[:split], sr=SR, hop_length=HOP)
        self.rms = librosa.feature.rms(S=S, hop_length=HOP)[0]
        C = np.abs(librosa.cqt(self.y, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C2"), n_bins=BINS_OCT * 6, bins_per_octave=BINS_OCT)).astype(np.float32)
        self.C = C
        db = librosa.amplitude_to_db(C, ref=float(np.percentile(C, 99.99)))
        near = gaussian_filter1d(maximum_filter1d(db.max(0), int(3 * FPS)), FPS)
        self.local = db - np.maximum(near, -38)
        self.chroma = librosa.feature.chroma_cqt(C=C, bins_per_octave=BINS_OCT, n_chroma=12)
        self.melody = mel.melody(self.notes, self.duration)
        downs, self.metre = mel.bars(self.beats, heard["bars"])
        self.bars = self.beats[downs] if len(self.beats) >= 8 else np.arange(0, self.duration, 2.0)
        # the beats used, filled evenly where none were heard
        self.bars = fill(self.bars, self.duration)
        self.attacks = {"treble": attacks(self.treble, librosa), "bass": attacks(self.bass, librosa)}
        # themes are compared with everything that was heard as melody
        raw = mel.melody(self.notes, self.duration, height=.009, clean=False)
        found = themes.find(self.notes, raw, mel.FRAME, self.onset, FPS, self.beats, self.duration, shortest=shortest, longest=longest)
        self.sections = self.snap(found["sections"])
        self.lanes, self.lane_step = instruments(heard)
        # nothing in the bass: no accompaniment to speak of
        low = (C[:60] ** 2).sum(0) / ((C ** 2).sum(0) + 1e-9)
        self.no_bass = gaussian_filter1d(low, 1.2 * FPS)
        self.leading = leading(self.lanes, self.lane_step, self.no_bass, self.duration)

    def snap(self, sections):
        """Theme sections on bar lines, without overlap, and what lies
        between them as free sections."""
        edges = np.r_[0.0, self.bars[(self.bars > .5) & (self.bars < self.duration - .5)], self.duration]
        near = lambda t: float(edges[np.argmin(np.abs(edges - t))])
        out, last = [], 0.0
        first_shift = {}
        for s in sections:
            a, b = max(near(s["start"]), last), near(s["end"])
            if b - a < 2.5:
                continue
            if a - last > .01 and (a - last < 3.0):  # a gap too short to be a section
                if out:
                    out[-1]["end"] = a
                else:
                    a = last
            elif a - last > .01:
                out.append({"start": last, "end": a, "theme": None, "shift": 0, "sure": 0})
            shift = s["shift"]
            first_shift.setdefault(s["theme"], shift)
            out.append({"start": a, "end": b, "theme": s["theme"], "shift": (shift - first_shift[s["theme"]]) % 12, "sure": s["sure"]})
            last = b
        if self.duration - last > 3.0:
            out.append({"start": last, "end": self.duration, "theme": None, "shift": 0, "sure": 0})
        elif out:
            out[-1]["end"] = self.duration
        # letters without holes, as the piece brings them
        names = {}
        for s in out:
            if s["theme"] is not None:
                s["theme"] = names.setdefault(s["theme"], len(names))
        return out or [{"start": 0.0, "end": self.duration, "theme": None, "shift": 0, "sure": 0}]

    def words(self, section):
        """Groups of 1, 2, 4 or 8 bars, about 6 s each."""
        a, b = section["start"], section["end"]
        inner = self.bars[(self.bars > a + .3) & (self.bars < b - .3)]
        edges = np.r_[a, inner, b]
        bar = float(np.median(np.diff(edges))) if len(edges) > 2 else b - a
        k = min((1, 2, 4, 8), key=lambda n: abs(math.log(n * bar / 6)))
        cuts = list(range(0, len(edges) - 1, k))
        if len(cuts) > 1 and (len(edges) - 1 - cuts[-1]) <= k / 2 and edges[-1] - edges[cuts[-1]] < 3:
            cuts.pop()
        cuts.append(len(edges) - 1)
        return [(edges[i:j + 1]) for i, j in zip(cuts[:-1], cuts[1:])]


def fill(bars, duration):
    d = float(np.median(np.diff(bars)))
    out = [float(bars[0])]
    for x in bars[1:]:
        n = max(1, int(round((x - out[-1]) / d)))
        out.extend(np.linspace(out[-1], x, n + 1)[1:])
    while out[0] - d > .2:
        out.insert(0, out[0] - d)
    while out[-1] + d < duration - .2:
        out.append(out[-1] + d)
    return np.array(out)


def attacks(envelope, librosa):
    """(time, strength 0..1) of every attack, against what is near: the
    rhythm of a quiet passage is as clear as that of a loud one."""
    near = gaussian_filter1d(maximum_filter1d(envelope, int(6 * FPS)), FPS)
    e = envelope / np.maximum(near, .35 * np.percentile(envelope, 98))
    at = librosa.util.peak_pick(e, pre_max=3, post_max=3, pre_avg=8, post_avg=8, delta=.1, wait=4)
    return np.array([(i / FPS, min(1.0, e[i])) for i in at if e[i] > .18]).reshape(-1, 2)


def instruments(heard):
    names = [str(n) for n in heard["names"]]
    lanes = {}
    for label, sources in FAMILIES:
        v = heard["presence"][:, [names.index(s) for s in sources]].max(1)
        lanes[label] = median_filter(v, 3)
    # what is already named more precisely is not "some woodwind" as well
    lanes["Holzbläser"] = np.clip(lanes["Holzbläser"] - .6 * np.maximum(lanes["Flöte"], lanes["Klarinette"]), 0, 1)
    return lanes, float(heard["times"][1] - heard["times"][0])


def leading(lanes, step, low, duration):
    """Stretches where one instrument stands out. `solo`: and little else
    sounds. A guess with a number, not a fact."""
    n = len(next(iter(lanes.values())))
    smooth = {k: gaussian_filter1d(v, 1.0) for k, v in lanes.items()}
    thin = np.array([low[min(len(low) - 1, int(i * step * FPS))] for i in range(n)])
    thin = thin < .3 * np.median(thin)
    who = []
    for i in range(n):
        order = sorted(smooth, key=lambda k: -smooth[k][i])
        top = order[0]
        rel = STRINGS if top in STRINGS else BRASS if top in BRASS else {top}
        rival = max((smooth[k][i] for k in order if k not in rel), default=0)
        ok = smooth[top][i] > .11 and smooth[top][i] > 1.7 * rival
        who.append((top, smooth[top][i], thin[i]) if ok else None)
    out, i = [], 0
    while i < n:
        if who[i] is None:
            i += 1
            continue
        j = i
        strings = who[i][0] in STRINGS  # a section that thins out to one player begins anew
        while j < n and who[j] is not None and who[j][0] == who[i][0] and (not strings or who[j][2] == who[i][2]):
            j += 1
        if (j - i) * step >= 3:
            sure = float(np.mean([w[1] for w in who[i:j]]))
            out.append({"start": max(0, (i - .5) * step), "end": min(duration, (j - .5) * step), "name": who[i][0], "sure": round(sure, 2),
                        "solo": who[i][0] in WINDS or (who[i][0] == "Geige" and bool(np.mean([w[2] for w in who[i:j]]) > .5))})
        i = j
    return out


# ------------------------------------------------------------------ drawing
def word_pictures(r: Recording, edges, section, lo, hi, first):
    a, b = edges[0], edges[-1]
    W = (b - a) * PX
    x = lambda t: (np.asarray(t, float) - a) * PX
    s, e = int(a * FPS), max(int(a * FPS) + 2, int(b * FPS))
    color = THEME_COLORS[section["theme"] % 8] if section["theme"] is not None else FREE
    near_notes = r.notes[(r.notes[:, 0] < b) & (r.notes[:, 1] > a)]
    out = {"thema": {"band": theme_band(r, a, b, W, x, section, color, first)}, "key": {}, "rhythmus": {"puls": rhythm_band(r, edges, W, x)}}

    def staff(c):
        for o in range(int(lo // 12) * 12, int(hi) + 1, 12):
            if o > lo:
                y = H["key"] * (1 - (o - lo) / (hi - lo))
                c.line([(0, y), (W, y)], GRID, .6)
        for t in edges[1:-1]:
            c.line([(x(t), 0), (x(t), H["key"])], rgb("#d6cdbf"), .8)

    ypos = lambda p: H["key"] * (1 - (np.asarray(p, float) - lo) / (hi - lo))
    for variant in ("melodie", "noten", "klang"):
        c = Canvas(W, H["key"])
        if variant == "klang":
            b0, b1 = max(0, int((lo - 36) * 3)), min(BINS_OCT * 6, int((hi - 36) * 3))
            v = np.clip((r.local[b0:b1, s:e] + 34) / 30, 0, 1)[..., None] ** 1.2
            hue = HUE12[(np.round(np.arange(b0, b1) / 3).astype(int)) % 12]
            y1, y0 = ypos(36 + b0 / 3), ypos(36 + b1 / 3)
            c.image((PAPER * (1 - v) + hue[:, None] * v)[::-1], 0, max(0, y0), W, min(H["key"], y1) - max(0, y0))
        else:
            staff(c)
            for ns, ne, p, amp in near_notes:
                strength = float(np.clip((amp - .2) / .5, .12, 1))
                base = HUE12[int(p) % 12] if variant == "noten" else rgb("#8c8378")
                tone = PAPER * (1 - strength) + base * strength if variant == "noten" else PAPER * (1 - .55 * strength) + base * .55 * strength
                c.line([(x(max(ns, a)), ypos(p)), (x(min(ne, b)), ypos(p))], tone, (1.5 + 3 * strength) if variant == "noten" else 2.2)
        if variant == "melodie":
            draw_melody(c, r, a, b, x, ypos, color if section["theme"] is not None else INK)
        out["key"][variant] = c.out()
    out["glyph"] = {"uhr": clocks(r, edges, W, x), "rosette": rosettes(r, s, e, W)}
    sp = np.clip((r.local[:, s:e] + 34) / 32, 0, 1)
    nb = len(sp)
    sp = sp[:nb // 4 * 4].reshape(nb // 4, 4, -1).max(1)[..., None]
    hue = HUE12[(np.round(np.arange(2, nb, 4) / 3).astype(int)) % 12][:nb // 4]
    c = Canvas(W, H["strip"])
    c.image((PAPER * (1 - sp) + hue[:, None] * sp)[::-1], 0, 0, W, H["strip"])
    out["strip"] = {"spektrum": c.out()}
    return out, [0, *[float(x(t)) for t in edges[1:-1]], W]


def leader(l):
    return l["name"] + (" solo" if l["solo"] else "") + ("?" if l["sure"] < .22 else "")


def theme_band(r, a, b, W, x, section, color, first):
    c = Canvas(W, H["thema"])
    if section["theme"] is not None:
        c.poly([(0, 0), (W, 0), (W, 9), (0, 9)], color)
    else:
        c.line([(0, 5), (W, 5)], FREE, 1)
    for l in r.leading:
        if l["end"] > a and l["start"] < b:
            x0, x1 = x(max(l["start"], a)), x(min(l["end"], b))
            c.line([(x0, 31), (x1, 31)], INK if l["solo"] else MUTED, 2 if l["solo"] else 1)
    img = c.out()
    free_from = 0.0
    for l in r.leading:
        t = max(l["start"], a)
        if l["end"] - t > .8 and t < b and (l["start"] >= a - .05 or first):
            at = float(x(t)) + 2
            if at >= free_from:
                img = text_on(img, at, 28, leader(l), 14, INK if l["solo"] else MUTED, False, "ls")
                free_from = at + 9 * len(leader(l))
    return img


def draw_melody(c, r, a, b, x, ypos, color):
    i0, i1 = int(a / mel.FRAME), min(len(r.melody), int(b / mel.FRAME) + 1)
    m = r.melody[i0:i1]
    t = (np.arange(i0, i1) + .5) * mel.FRAME
    loud = r.rms / (np.percentile(r.rms, 97) + 1e-9)
    ok = ~np.isnan(m)
    runs = np.split(np.arange(len(m)), np.flatnonzero(np.diff(ok.astype(int)) != 0) + 1)
    for run in runs:
        if not len(run) or not ok[run[0]] or len(run) * mel.FRAME < .16:
            continue
        # a drawn line: it leaves a note gently and arrives at the next
        p = gaussian_filter1d(m[run], 1.3, mode="nearest")
        fine = np.linspace(0, len(run) - 1, len(run) * 4)
        px = np.interp(fine, np.arange(len(run)), x(t[run]))
        py = np.interp(fine, np.arange(len(run)), ypos(p))
        lv = np.interp(np.interp(fine, np.arange(len(run)), t[run]) * FPS, np.arange(len(loud)), loud).clip(.05, 1)
        for k in range(0, len(fine) - 4, 4):
            c.line(np.column_stack([px[k:k + 6], py[k:k + 6]]), color, 2.2 + 3.8 * lv[k])
        # note heads: where a new note is struck
        starts = [run[0], *[k for k in run[1:] if m[k] != m[k - 1]]]
        for k in starts:
            c.dot(float(x(t[k])), float(ypos(m[k])), 3.4, PAPER)
            c.dot(float(x(t[k])), float(ypos(m[k])), 2.6, INK)


def rhythm_band(r, edges, W, x):
    c = Canvas(W, H["rhythmus"])
    a, b = edges[0], edges[-1]
    mid, up, down = 38, 36, 22
    c.line([(0, mid), (W, mid)], GRID, 1)
    for t in edges[:-1]:
        c.line([(x(t), 0), (x(t), H["rhythmus"])], rgb("#a89e91"), 1.2)
    for kind, color, reach, sign in (("treble", INK, up, -1), ("bass", ORANGE, down, 1)):
        for t, v in r.attacks[kind]:
            if a <= t < b:
                px, h = float(x(t)), 2 + reach * v ** 1.3
                w = 1.4 + 2.6 * v
                c.poly([(px, mid), (px + w, mid), (px + w, mid + sign * h), (px, mid + sign * h)], color)
                # it dies away, like a drawn note
                c.poly([(px + w, mid), (px + w + 9 * v, mid), (px + w, mid + sign * h * .55)], color * .35 + PAPER * .65)
    for t in r.beats:
        if a - .02 <= t < b - .02:
            on_one = np.min(np.abs(edges - t)) < .06
            c.dot(float(x(t)), mid, 3.6 if on_one else 2.2, PAPER)
            c.dot(float(x(t)), mid, 2.8 if on_one else 1.5, BLUE)
    return c.out()


def clocks(r, edges, W, x):
    """One clock per bar (or per two, four where bars are short): twelve
    o'clock is the first beat; a dot for every attack, treble outside,
    bass inside. Equal rhythm = equal figure."""
    c = Canvas(W, H["glyph"])
    d = float(np.median(np.diff(edges)))
    k = next((n for n in (1, 2, 4, 8) if n * d * PX >= 54), 8)
    groups = [(edges[i], edges[min(i + k, len(edges) - 1)], min(k, len(edges) - 1 - i)) for i in range(0, len(edges) - 1, k)]
    for t0, t1, n in groups:
        if n < k and len(groups) > 1 and (t1 - t0) * PX < 40:
            continue
        cx, cy = float(x((t0 + t1) / 2)), H["glyph"] / 2
        c.ring(cx, cy, 20, rgb("#d6cdbf"), 1)
        beats = r.beats[(r.beats >= t0 - .03) & (r.beats < t1 - .03)]
        for bt in beats:
            an = 2 * np.pi * (bt - t0) / (t1 - t0)
            c.line([(cx + 18 * math.sin(an), cy - 18 * math.cos(an)), (cx + 22 * math.sin(an), cy - 22 * math.cos(an))], rgb("#a89e91"), 1)
        c.line([(cx, cy - 20), (cx, cy - 25)], INK, 1.2)
        poly = []
        for kind, color, rad in (("treble", INK, 20), ("bass", ORANGE, 11)):
            for t, v in r.attacks[kind]:
                if t0 - .03 <= t < t1 - .03:
                    an = 2 * np.pi * (t - t0) / (t1 - t0)
                    px, py = cx + rad * math.sin(an), cy - rad * math.cos(an)
                    if kind == "treble" and v > .35:
                        poly.append((px, py))
                    c.dot(px, py, 1.2 + 3 * v, color)
        if len(poly) > 2:
            c.line([*poly, poly[0]], rgb("#8c8378"), 1)
    return c.out()


def rosettes(r, s, e, W):
    c = Canvas(W, H["glyph"])
    count = max(1, round(W / 58))
    for g in range(count):
        a, b = s + (e - s) * g // count, s + (e - s) * (g + 1) // count
        ch = r.chroma[:, a:max(a + 1, b)].mean(1)
        ch = ch / (ch.max() + 1e-9)
        cx, cy, R = (g + .5) * W / count, H["glyph"] / 2, 24
        c.ring(cx, cy, R)
        for pc in range(12):
            an, rad = 2 * np.pi * FIFTHS[pc] / 12, R * (.12 + .88 * ch[pc] ** 2)
            c.line([(cx, cy), (cx + rad * math.sin(an), cy - rad * math.cos(an))], HUE12[pc], 3)
    return c.out()


def strip(r: Recording, width, rows=72, band=20):
    """For the spiral: the theme on the outside, the sound below it."""
    C = r.C
    n = C.shape[1] // 16
    nb = C.shape[0]
    coarse = C[:nb // 3 * 3, :n * 16].reshape(nb // 3, 3, n, 16).mean((1, 3))
    d = 20 * np.log10(coarse / np.percentile(coarse, 99.9) + 1e-6)
    pcs = np.arange(nb // 3) % 12
    ch = np.array([np.convolve(coarse[pcs == p].sum(0), np.hanning(21), "same") for p in range(12)])
    z = (ch * np.exp(2j * np.pi * np.array(FIFTHS) / 12)[:, None]).sum(0)
    tint = np.array([fifths_color(p) for p in (np.angle(z) / (2 * np.pi) * 12) % 12])
    v = np.clip((d + 48) / 44, 0, 1)[..., None] ** .7
    sound = (TRACK * (1 - v) + tint[None] * v)[::-1]
    top = np.empty((band, width, 3))
    top[:] = rgb("#ddd5c9")
    for s in r.sections:
        if s["theme"] is not None:
            top[:, int(s["start"] / r.duration * width):int(s["end"] / r.duration * width)] = THEME_COLORS[s["theme"] % 8]
    return np.concatenate([top, fit(sound, width, rows - band)]), fit(sound, width, rows)


def shift_text(shift):
    if not shift:
        return ""
    return f"andere Tonart ({'+' + str(shift) if shift <= 6 else '−' + str(12 - shift)} Halbtöne)"


def export(Work, hexa, out: Path, ident, title, short, subtitle, recordings, shortest=10.0, longest=40.0):
    work = Work(out, ident, title=title, short=short, icon="music_note", group="musik", unit="s", height=220, subtitle=subtitle)
    work.m["bands"] = [{"id": i, "name": n, "height": h, "options": [{"id": o, "label": l} for o, l in opts]} for i, n, h, opts in BANDS]
    work.m["legend"] = [["Wort", "Eine Gruppe von Takten, etwa 6 s. Trennstelle: der Taktstrich."],
                        ["Absatz", "Ein Thema, oder das Stück bis zum nächsten."],
                        ["Thema", "A, B, C: Stellen, die sich melodisch, harmonisch und rhythmisch wiederholen, auch in anderer Tonart. Automatisch gefunden. Grau: kommt nicht wieder."],
                        ["Melodielinie", "Die Stimme, die am meisten hervortritt; Dicke = Lautstärke, Farbe = Thema, Punkte = neue Töne. Geschätzt."],
                        ["Rhythmus", "Jeder Anschlag ein Strich: oben hohe Töne, unten (orange) der Bass. Blaue Punkte: Schläge, groß auf der Eins."],
                        ["Rhythmus-Uhr", "Ein Takt als Kreis, oben die Eins. Gleicher Rhythmus ergibt die gleiche Figur."],
                        ["Instrument", "Was am deutlichsten hervortritt. „solo“: ein Bläser, oder eine Geige, während sonst wenig klingt. Geschätzt, mit „?“ sehr unsicher. Oboe und Fagott kennt das Modell nicht und hält sie für etwas anderes."],
                        ["Streifen", "Spektrum je Moment; Farbe = Ort im Quintenzirkel."]]
    t0, parts, recs = 0.0, [], []
    for path, name in recordings:
        r = Recording(path, shortest, longest)
        recs.append((r, t0, name))
        t0 += r.duration
        print(f"   {name}: Takt {r.metre}, {''.join('-' if s['theme'] is None else LETTERS[s['theme']] for s in r.sections)}; führend: {', '.join(sorted({l['name'] for l in r.leading}))}", flush=True)
    total = t0
    themes_out, leads, used = [], [], set()
    for k, (r, off, name) in enumerate(recs):
        p = r.notes[:, 2]
        lo, hi = float(np.percentile(p, 1)) - 2, float(np.percentile(p, 99.3)) + 3
        work.chapter(name, off, off + r.duration)
        target = work.dir / r.path.name
        if not target.exists():
            os.link(r.path, target)
        work.m["audio"].append({"file": r.path.name, "start": off, "end": off + r.duration})
        for s in r.sections:
            letter = None if s["theme"] is None else LETTERS[s["theme"] % 26]
            color = hexa(THEME_COLORS[s["theme"] % 8]) if letter else None
            if letter:
                used.add((letter, color))
            themes_out.append({"start": off + s["start"], "end": off + s["end"], "letter": letter, "color": color, "chapter": k, "shift": s["shift"], "sure": round(s["sure"], 2)})
            groups = r.words(s)
            for g, edges in enumerate(groups):
                if g == 0 or (letter is None and g % 8 == 0):
                    label = shift_text(s["shift"]) if g == 0 else ""
                    work.paragraph(off + edges[0], label)
                    work.m["paragraphs"][-1].update(letter=letter, color=color, chapter=k)
                lead = [l for l in r.leading if l["start"] < edges[-1] and l["end"] > edges[0]]
                info = ", ".join(dict.fromkeys(leader(l) for l in lead))
                work.word(off + edges[0], off + edges[-1], word_pictures(r, edges, s, lo, hi, g == 0), f"Thema {letter}" if letter else "frei", f"{len(edges) - 1} Takte{'; ' + info if info else ''}")
        for l in r.leading:
            leads.append({**l, "start": off + l["start"], "end": off + l["end"], "chapter": k})
        r.y = None
    work.m["length"] = total
    work.m["key"] = [[c, f"Thema {l}"] for l, c in sorted(used)]
    columns = 600
    lanes = {n: np.zeros(columns) for n, _ in FAMILIES}
    loud = np.zeros(columns)
    for r, off, _ in recs:
        c0, c1 = int(off / total * columns), int(math.ceil((off + r.duration) / total * columns))
        for c in range(c0, min(c1, columns)):
            t = min(max(0, (c + .5) / columns * total - off), r.duration - .1)
            w = total / columns / 2
            for n, v in r.lanes.items():
                lanes[n][c] = v[max(0, int((t - w) / r.lane_step)):int((t + w) / r.lane_step) + 1].mean()
            loud[c] = r.rms[max(0, int((t - w) * FPS)):int((t + w) * FPS) + 1].max()
    keep = [n for n in lanes if np.percentile(lanes[n], 97) > .06]
    work.m["form"] = {"themes": themes_out, "leading": leads, "loudness": [round(float(v), 3) for v in loud / loud.max()],
                      "lanes": [{"name": n, "values": [round(float(min(1, v / .35)) ** .7, 2) for v in lanes[n]]} for n in keep]}
    strips = [strip(r, max(1, round(9000 * r.duration / total))) for r, _, _ in recs]
    work.spiral("themen", "Themen und Klang", "equal", spiral_of(np.concatenate([s[0] for s in strips], 1)))
    work.spiral("klang", "Nur Klang", "equal", spiral_of(np.concatenate([s[1] for s in strips], 1)))
    return work.done()


PIECES = {
    "bergkoenig": ("musik-bergkoenig", "Grieg: In der Halle des Bergkönigs", "Grieg, Bergkönig", "Musopen (gemeinfrei). Ein Thema, immer wieder, immer schneller.", ["Alla marcia"], 8, 40),
    "morgenstimmung": ("musik-grieg", "Grieg: Morgenstimmung", "Grieg, Morgenstimmung", "Musopen (gemeinfrei). Beginnt mit Flöte und Oboe im Wechsel.", ["Allegretto pastorale"], 8, 30),
    "steppe": ("musik-borodin", "Borodin: Eine Steppenskizze aus Mittelasien", "Borodin, Steppe", "Musopen (gemeinfrei). Ein russisches und ein orientalisches Thema, am Ende beide zugleich.", ["Allegretto con moto"], 11, 40),
    "moldau": ("musik-moldau", "Smetana: Die Moldau", "Smetana, Moldau", "Musopen (gemeinfrei). Das Flussthema kehrt wieder, dazwischen Jagd, Hochzeit, Mondschein, Stromschnellen.", ["Vltava"], 12, 45),
    "fruehling": ("musik-vivaldi", "Vivaldi: Der Frühling", "Vivaldi, Frühling", "John Harrison, Wichita State University Chamber Players (CC BY-SA 3.0). Ritornell im Wechsel mit der Solo-Geige.", ["I. Allegro", "II. Largo", "III. Allegro pastorale"], 8, 40),
    "goldberg": ("musik-goldberg", "Bach: Goldberg-Variationen, Aria und Variation 1", "Bach, Goldberg", "Musopen-Sammlung (gemeinfrei). Jede Hälfte wird wiederholt: A A B B.", ["Aria", "Variation 1"], 20, 80),
    "rondo": ("musik-schubert", "Schubert: Rondo aus der Sonate A-Dur D 959", "Schubert, Rondo", "Musopen (gemeinfrei). Ein Rondo: Das Hauptthema kehrt immer wieder.", ["Rondo. Allegretto"], 14, 60),
    "musik": ("musik", "Beethoven, Sinfonie Nr. 3 „Eroica“", "Beethoven, Eroica", "Aufnahme Musopen (gemeinfrei), archive.org. Vier Sätze, 48 Minuten.", ["I. Allegro con brio", "II. Marcia funebre: Adagio assai", "III. Scherzo: Allegro vivace", "IV. Finale: Allegro molto"], 12, 45),
}


def piece(ident, data, out, Work, hexa):
    folder, title, short, subtitle, names, shortest, longest = PIECES[ident]
    files = sorted((data / folder).glob("*.mp3"))
    return export(Work, hexa, out, ident, title, short, subtitle, list(zip(files, names, strict=True)), shortest, longest)
