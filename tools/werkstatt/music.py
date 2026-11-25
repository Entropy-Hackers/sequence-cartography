"""Music for the workshop: one piece = one or more recordings (movements),
with or without its score.

Bands of a word, from top to bottom:

    instrument  which one leads
    noten       notes and voices | voices only | sound
    rhythmus    every attack by its energy and sharpness, on one scale for all pieces
    dynamik     loudness (EBU R 128), against the whole work
    tempo       against the basic tempo
    harmonie    circle of fifths with the key and the chords | one clock per bar
    streifen    spectrum per moment
"""

from __future__ import annotations

import bisect
import math
import os
import re
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, median_filter

import barlines
import forms
import harmony
import listen
import loudness
import melody as mel
import notation as nt
import score
import tempo
from pictures import FIFTHS, INK, MUTED, ORANGE, PAPER, TRACK, Canvas, fifths_color, fit, rgb, spiral_of, text_on

SR, HOP, BINS_OCT = 22050, 512, 36
FPS = SR / HOP
PX = 78  # per second, at least
BANDS = [("instrument", "Instrument", 22, [("band", "Band")]),
         ("noten", "Noten", 200, [("noten", "Noten und Stimmen"), ("stimmen", "Nur Stimmlinien"), ("klang", "Klangbild")]),
         ("rhythmus", "Rhythmus", 78, [("energie", "Anschläge")]),
         ("dynamik", "Dynamik", 44, [("laut", "Lautstärke")]),
         ("tempo", "Tempo", 34, [("kurve", "Kurve")]),
         ("harmonie", "Harmonie", 84, [("kreis", "Quintenkreis mit Tonart"), ("uhr", "Rhythmus-Uhr je Takt")]),
         ("streifen", "Streifen", 34, [("spektrum", "Spektrum")])]
H = {b[0]: b[2] for b in BANDS}
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
HUE12 = np.array([fifths_color(FIFTHS[pc]) for pc in range(12)])

# what AudioSet calls it -> what we call it; the winds come from winds.py
FAMILIES = [("Geige", ["Violin, fiddle"]), ("Tiefe Streicher", ["Cello", "Double bass"]), ("Harfe", ["Harp"]), ("Pauke", ["Timpani"])]
WINDS = {"Flöte": ("Flöte",), "Oboe, Englischhorn": ("Oboe", "Englischhorn"), "Klarinette": ("Klarinette",), "Fagott": ("Fagott",), "Horn": ("Horn",),
         "Trompete, Posaune": ("Trompete, Posaune",)}
# beat of a metre: (length in whole notes, as text)
BEATS = {"3/4": (1 / 4, "♩"), "2/4": (1 / 4, "♩"), "4/4": (1 / 4, "♩"), "2/2": (1 / 2, "Halbe"), "3/8": (1 / 8, "♪"), "6/8": (3 / 8, "♩."), "9/8": (3 / 8, "♩."),
         "12/8": (3 / 8, "♩."), "12/16": (3 / 16, "♪.")}


class Recording:
    def __init__(self, path: Path, written=None, metre=None, solo=None, form=None, home=None, movement=1):
        import librosa
        self.path, self.solo, self.form, self.home, self.movement = path, solo, form, home, movement
        self.y, _ = librosa.load(path, sr=SR, mono=True)
        self.duration = len(self.y) / SR
        heard = listen.listen(path)
        self.heard = heard["notes"]
        S = np.abs(librosa.stft(self.y, n_fft=2048, hop_length=HOP))
        self.rms = librosa.feature.rms(S=S, hop_length=HOP)[0]
        self.loud = loudness.measure(self.y, SR)
        self.level = gaussian_filter1d(self.loud["momentary"], 2.5)
        C = np.abs(librosa.cqt(self.y, sr=SR, hop_length=HOP, fmin=librosa.note_to_hz("C2"), n_bins=BINS_OCT * 6, bins_per_octave=BINS_OCT)).astype(np.float32)
        self.C = C
        db = librosa.amplitude_to_db(C, ref=float(np.percentile(C, 99.99)))
        near = gaussian_filter1d(maximum_filter1d(db.max(0), int(3 * FPS)), FPS)
        self.local = db - np.maximum(near, -38)
        self.chroma = librosa.feature.chroma_cqt(C=C, bins_per_octave=BINS_OCT, n_chroma=12, norm=None)
        self.parts = None
        if written:
            self.from_score(written, metre)
        else:
            self.from_sound(heard)
        self.find_rhythm(librosa)
        self.known_bars(heard)
        self.find_harmony()
        self.find_timpani(heard)
        self.marks = self.written_marks() if written else self.heard_marks()
        self.marks.sort(key=lambda m: m.start)
        self.mark_starts = [m.start for m in self.marks]
        self.staff = nt.Staff([m.step for m in self.marks if m.voice >= 0] or [0], H["noten"])
        self.find_tempo()
        self.headings = self.published()
        self.lanes, self.lane_step = instruments(heard)
        low = (C[:60] ** 2).sum(0) / ((C ** 2).sum(0) + 1e-9)
        self.leading = [] if solo else self.voices_of or leading(self.lanes, self.lane_step, gaussian_filter1d(low, 1.2 * FPS), self.duration)
        # as fast as the notes come, so that their heads stand apart
        tops = [m.start for m in self.marks if m.voice >= 0 and not m.small]
        gaps = np.diff(np.unique(np.round(tops, 2))) if len(tops) > 10 else np.array([.2])
        self.px = float(np.clip(11 / max(.02, np.percentile(gaps[gaps > .03], 12)), PX, 125)) if (gaps > .03).any() else PX
        self.y = None

    # ------------------------------------------------------- score or sound
    def from_score(self, path, metre):
        notes = score.read(path)
        score.voices(notes)
        self.notes, parts, at, self.fit, _ = score.as_played(notes, self.y, self.heard)
        start = {}
        for n in self.notes:
            q = n.onset - n.position
            start[n.bar] = min(start.get(n.bar, 1e9), q)
        self.bar_q = np.array(sorted(start.values()))
        end_q = max(n.onset + n.length for n in self.notes)
        self.bars = np.array([at(q) for q in self.bar_q])
        unit, self.beat_name = BEATS.get(metre, (1 / 4, "♩"))
        self.unit, self.metre = unit, metre
        grid = []
        for a, b in zip(self.bar_q, np.r_[self.bar_q[1:], end_q]):
            grid.extend(np.arange(a, b - 1e-6, unit))
        self.beat_q = np.array(grid)
        self.beats = np.array([at(q) for q in self.beat_q])
        edges = [at(min(start.values()) if i == 0 else start[a]) for i, (a, _, _) in enumerate(parts)]
        edges[0] = 0.0
        self.parts = [(edges[i], edges[i + 1] if i + 1 < len(parts) else self.duration, "ABCDEFG".index(parts[i][2])) for i in range(len(parts))]

    def from_sound(self, heard):
        self.beats = heard["beats"]
        downs, m = mel.bars(self.beats, heard["bars"])
        self.metre = f"{m}er-Takt"
        self.beat_name = "♩"
        bars = self.beats[downs] if len(self.beats) >= 8 else np.arange(0, self.duration, 2.0)
        self.bars = fill(bars, self.duration)

    def known_bars(self, heard):
        """The bars a score counts, put where they are."""
        self.named, self.voices_of = [], []
        if self.parts or not self.form:
            return
        fps = SR / 256
        t, bpm = tempo.track(self.rise, fps, self.beats, self.duration)
        strong = self.heard[self.heard[:, 3] > np.percentile(self.heard[:, 3], 25)]
        start, end = float(strong[:, 0].min()), float(min(self.duration, strong[:, 1].max()))
        if self.form == "hauptstimme":
            bars, beats, heads, leads = forms.hauptstimme(self.path.parent.parent / "noten/hauptstimme", self.movement, end - start, float(np.nanmedian(bpm)))
            weights, marks = [beats] * len(bars), []
        else:
            _, counts, heads, known = self.form
            weights = [b for n, b in counts for _ in range(n)]
            marks, leads = [(bar - 1, s) for bar, s in known.items()], []
        x = barlines.fit(weights, self.rise, fps, heard["beats"], heard["bars"], self.duration, t, bpm, start, end, marks)
        self.bars = x[:-1]
        self.metre = f"{weights[0]}er-Takt" if len(set(weights)) == 1 else ""
        # beats: those heard in the bar, else evenly
        self.beats = np.concatenate([np.linspace(a, b, w + 1)[:-1] for a, b, w in zip(x[:-1], x[1:], weights)])
        self.named = [(0.0 if bar == 1 else float(x[bar - 1]), style, title) for bar, hs in heads for style, title in hs]
        at = [(float(x[bar - 1] + f * (x[bar] - x[bar - 1])), name) for bar, f, name, _ in leads]
        for (s, name), nxt in zip(at, [*at[1:], (end, "")]):
            if self.voices_of and self.voices_of[-1]["name"] == name and s - self.voices_of[-1]["end"] < .2:
                self.voices_of[-1]["end"] = nxt[0]
            elif nxt[0] - s > .3:
                self.voices_of.append({"start": s, "end": nxt[0], "name": name, "sure": 1.0, "solo": False})

    # -------------------------------------------------------------- harmony
    def pitch_classes(self, edges):
        """How much every pitch class sounds between the edges."""
        out = np.zeros((len(edges) - 1, 12))
        rows = [(n.start, n.end, n.pitch, 1.0) for n in self.notes if n.grace == 0] if self.parts else self.heard
        for s, e, p, a in rows:
            i = max(0, int(np.searchsorted(edges, s, "right")) - 1)
            while i < len(out) and edges[i] < e:
                out[i, int(p) % 12] += a * max(0, min(e, edges[i + 1]) - max(s, edges[i])) ** .8
                i += 1
        if self.parts:
            return out
        ch = np.array([self.chroma[:, int(a * FPS):max(int(a * FPS) + 1, int(b * FPS))].mean(1) if int(a * FPS) < self.chroma.shape[1] else np.zeros(12) for a, b in zip(edges[:-1], edges[1:])])
        unit = lambda M: M / (M.sum(1, keepdims=True) + 1e-9)
        return unit(out) + .7 * unit(ch)

    def find_harmony(self):
        edges = np.arange(0, self.duration + 1, 1.0)
        pcs = self.pitch_classes(edges)
        self.key_path, self.key_sure = harmony.keys(pcs, weight=4.0)
        self.key_gain = harmony.gains(pcs, 4.0)
        self.keys = [(a, b, k, float(self.key_sure[int(a):max(int(a) + 1, int(b))].mean())) for a, b, k in harmony.segments(self.key_path, 1.0, self.duration)]
        long = {}
        for a, b, k, _ in self.keys:
            long[k] = long.get(k, 0) + b - a
        first, last = self.keys[0][2], self.keys[-1][2]
        # the key of the piece: the one it spends most time in; first and last count more
        for k in (first, last):
            long[k] += .15 * self.duration
        self.key = max(long, key=long.get)
        b = np.r_[self.beats, self.duration] if len(self.beats) > 4 else np.arange(0, self.duration + .5, .5)
        self.chord_t = b[:-1]
        self.chords = harmony.chords(self.pitch_classes(b), self.key_path[np.clip(b[:-1].astype(int), 0, len(self.key_path) - 1)])

    def key_at(self, t):
        return int(self.key_path[min(len(self.key_path) - 1, max(0, int(t)))])

    # ---------------------------------------------------------------- notes
    def written_marks(self):
        out = []
        strong = {}
        for s, _, p, a in self.heard:
            strong.setdefault(int(p), []).append((s, a))
        last: dict = {}
        ups = {}
        for v in {n.voice for n in self.notes}:
            for st in (0, 1):
                ps = [n.pitch for n in self.notes if n.voice == v and n.staff == st]
                if ps:
                    ups[(v, st)] = float(np.median(ps))
        for n in self.notes:
            others = [m for (v, st), m in ups.items() if st == n.staff and v != n.voice and v >= 0 and m]
            mine = ups.get((n.voice, n.staff), n.pitch)
            if others and len([1 for (v, st) in ups if st == n.staff and sum(1 for x in self.notes[:0]) == 0]) > 1:
                up = mine >= max(others)
            else:
                up = n.step < (6 if n.staff == 0 else -6)
            sign = {1: "♯", -1: "♭", 0: "♮", 2: "♯♯", -2: "♭♭"}[n.alter] if n.alter != nt.signature(self.key).get(n.step % 7, 0) else ""
            spot = (n.bar, n.step, n.staff)  # an accidental holds to the bar line
            if sign and last.get(spot) == n.alter:
                sign = ""
            elif not sign and spot in last and last[spot] != n.alter:
                sign = {1: "♯", -1: "♭", 0: "♮"}.get(n.alter, "")
            last[spot] = n.alter
            near = [a for s, a in strong.get(n.pitch, []) if abs(s - n.start) < .12]
            out.append(nt.Mark(n.start, n.end, n.step, "" if n.tied else sign, n.log, n.dots, n.voice, float(np.clip(max(near, default=.35) / .8, .2, 1)),
                               beat=(n.bar, int(n.position / self.unit + 1e-6)), up=up, small=n.grace != 0, tied=n.tied))
        return out

    def heard_marks(self):
        """From what was heard: voices first, then what else sounds clearly."""
        notes = self.heard
        med = float(np.percentile(notes[:, 3], 50))
        lines = [mel.line(notes, self.duration, .013, .62 * med)]
        used = set(lines[0][:, 0].astype(int))
        rest = np.array([i for i in range(len(notes)) if i not in used], int)
        bass = mel.line(notes[rest], self.duration, -.012, .70 * med)
        bass[:, 0] = rest[bass[:, 0].astype(int)] if len(bass) else bass[:, 0]
        used |= set(bass[:, 0].astype(int))
        rest = np.array([i for i in range(len(notes)) if i not in used], int)
        inner = []
        for _ in range(2):
            l = mel.line(notes[rest], self.duration, .002, 1.05 * med)
            if len(l):
                l[:, 0] = rest[l[:, 0].astype(int)]
            inner.append(l)
            used |= set(l[:, 0].astype(int))
            rest = np.array([i for i in range(len(notes)) if i not in used], int)
        lines += inner + [bass]
        beat = float(np.median(np.diff(self.beats))) if len(self.beats) > 4 else .5
        grid = self.beats if len(self.beats) > 4 else np.arange(0, self.duration, .5)
        top = np.percentile(notes[:, 3], 95)
        out = []
        taken = []
        drum = lambda s, p: p < 57 and any(a - .1 <= s <= b for a, b in self.rolls)
        def mark(s, e, p, a, voice, until):
            step, alter = nt.spell(int(p), self.key_at(s))
            i = max(0, int(np.searchsorted(grid, s + .04, "right")) - 1)
            local = grid[i + 1] - grid[i] if i + 1 < len(grid) else beat
            length = max(e - s, min(until - s, 1.15 * (e - s))) / max(.15, local)
            log = 0 if length > 3.2 else 1 if length > 1.6 else 2 if length > .75 else 3 if length > .36 else 4
            return nt.Mark(s, e, step, nt.accidental(step, alter, self.key_at(s)), log, 0, voice, float(np.clip(a / top, .15, 1)), beat=i, up=voice in (0, 2))
        struck = np.array([s[0] for s in self.strokes if s[1] > .12])
        for v, l in enumerate(lines):
            # a held note that was heard in pieces is one note
            whole = []
            for _, s, e, p, a in l:
                anew = len(struck) and np.min(np.abs(struck - s)) < .07
                if whole and whole[-1][2] == p and s - whole[-1][1] < .16 and not anew:
                    whole[-1][1], whole[-1][3] = e, max(a, whole[-1][3])
                else:
                    whole.append([s, e, p, a])
            # too short to be meant, and not struck: a slip of the model
            whole = [w for w in whole if w[1] - w[0] >= .11 or (len(struck) and np.min(np.abs(struck - w[0])) < .05)]
            whole = [w for w in whole if not drum(w[0], w[2])]
            for k, (s, e, p, a) in enumerate(whole):
                until = whole[k + 1][0] if k + 1 < len(whole) else e + 1
                out.append(mark(s, e, p, a, v, until))
                taken.append((s, e, p))
        # what is left: only what is clear, and no overtone of something drawn
        taken.sort()
        begin = [x[0] for x in taken]
        strong = np.percentile(notes[:, 3], 72)
        for i in rest:
            s, e, p, a = notes[i]
            if a < strong or e - s < .12 or drum(s, p):
                continue
            j = bisect.bisect_left(begin, s - 1.0)
            over = False
            while j < len(taken) and begin[j] < s + .1:
                if taken[j][1] > s and (p - taken[j][2]) in (0, 12, 19, 24, 28):
                    over = True
                    break
                j += 1
            if not over:
                out.append(mark(s, e, p, a, -1, e))
        return out

    # ------------------------------------------------------ rhythm and tempo
    def find_rhythm(self, librosa):
        """Every attack with its energy and sharpness. Sharpness: how steeply
        the sound rises (dB in 35 ms), no matter how loud it is. Pulse: how
        evenly the attacks come. Both on one scale for all pieces."""
        hop = 256
        fps = SR / hop
        S = librosa.feature.melspectrogram(y=self.y, sr=SR, n_fft=1024, hop_length=hop, n_mels=64, fmax=8000)
        db = 10 * np.log10(S + 1e-6 * np.percentile(S, 99.9))
        split = int(np.argmin(np.abs(librosa.mel_frequencies(64, fmax=8000) - 260)))
        rise = np.concatenate([np.zeros((64, 3)), np.maximum(0, db[:, 3:] - db[:, :-3])], 1)
        env = self.rise = rise.mean(0)
        n = len(env)
        win, step = int(6 * fps), int(1.5 * fps)
        pulse_t, pulse = [], []
        for a in range(0, max(1, n - win // 2), step):
            w = env[a:a + win]
            w = w - w.mean()
            ac = np.correlate(w, w, "full")[len(w) - 1:]
            lo, hi = int(.2 * fps), min(len(ac) - 1, int(1.6 * fps))
            pulse_t.append((a + len(w) / 2) / fps)
            pulse.append(ac[lo:hi].max() / (ac[0] + 1e-9) if hi > lo else 0)
        self.pulse = (np.array(pulse_t), gaussian_filter1d(np.array(pulse), 1.0))
        self.strokes = []
        for low, bands in ((False, slice(split, None)), (True, slice(0, split))):
            e = rise[bands].mean(0)
            at = librosa.util.peak_pick(e, pre_max=5, post_max=5, pre_avg=20, post_avg=20, delta=.8 if not low else 1.2, wait=7)
            for i in at:
                t = i / fps
                r = float(e[i]) if not low else float(e[i]) * .8
                sharp = float(np.clip((r - 1.4) / 6.5, 0, 1))
                p = float(np.clip((np.interp(t, *self.pulse) - .08) / .5, 0, 1))
                j = min(len(self.loud["momentary"]) - 1, int((t + .12) / loudness.HOP))
                self.strokes.append([t, sharp, p, low, float(self.loud["momentary"][j])])
        self.strokes.sort(key=lambda s: s[0])

    def energies(self, ref):
        """Strokes as drawn, once the loudness of the whole work is known."""
        out = []
        for t, sharp, p, low, lev in self.strokes:
            strong = float(np.clip((lev - ref + 24) / 27, 0, 1))
            e = min(1.0, 1.25 * (sharp + .06) ** .75 * (.35 + .65 * p) * strong ** .9)
            out.append((t, e, min(1.0, sharp * (.6 + .6 * p)), low))
        return out

    def find_timpani(self, heard):
        """Rolls (start, end) and single strokes, where a model heard timpani
        for sure. A second is all it knows; the low sound tells the rest."""
        self.rolls, self.drums = [], []
        if self.solo or self.parts:
            return
        p = heard["presence"][:, [str(n) for n in heard["names"]].index("Timpani")]
        low = 10 * np.log10((self.C[int(BINS_OCT * .3):int(BINS_OCT * 2)] ** 2).sum(0) + 1e-9)
        low = gaussian_filter1d(low, .06 * FPS)
        i = 0
        while i < len(p):
            if p[i] < .15:
                i += 1
                continue
            j = i
            while j < len(p) and p[j] >= .15:
                j += 1
            if p[i:j].max() >= .28:
                a, b = max(0, i - 1.5), min(self.duration, j + 1.0)
                f0 = int(a * FPS)
                w = low[f0:int(b * FPS)]
                on = w > w.max() - 13
                for run in np.split(np.arange(len(w)), np.flatnonzero(np.diff(on.astype(int))) + 1):
                    if not len(run) or not on[run[0]]:
                        continue
                    s, e = (f0 + run[0]) / FPS, (f0 + run[-1]) / FPS
                    if e - s >= 1.2:
                        self.rolls.append((s, e))
                    elif e - s > .1:
                        self.drums.append(s)
            i = j

    def find_tempo(self):
        """From the score's beats exactly, else from what is heard."""
        if not self.parts:
            hop = 256
            self.tempo_t, self.bpm = tempo.track(self.rise, SR / hop, self.beats, self.duration)
            quiet = np.interp(self.tempo_t, np.arange(len(self.level)) * loudness.HOP, self.level) < self.loud["integrated"] - 30
            self.bpm = np.where(quiet, np.nan, self.bpm)
        elif len(self.beats) > 7:
            b = self.beats
            d = median_filter(np.diff(b), 3, mode="nearest")
            self.tempo_t, self.bpm = (b[:-1] + b[1:]) / 2, np.exp(gaussian_filter1d(np.log(60 / np.maximum(d, .05)), 2.0, mode="nearest"))
        else:
            self.tempo_t, self.bpm = np.array([0, self.duration]), np.array([60.0, 60.0])
        if np.isnan(self.bpm).all():
            self.bpm = np.full(len(self.bpm), 60.0)
        self.base = float(np.nanmedian(self.bpm))

    def about(self):
        key = harmony.name(self.key)
        parts = [key if self.home in (None, key) else f"{self.home} (am längsten {key})", self.metre if self.metre else "", f"{self.beat_name} {'=' if self.beat_name == 'Halbe' else '≈'} {self.base:.0f}"]
        return " · ".join(p for p in parts if p)

    # ----------------------------------------------------------------- form
    def published(self):
        """(start, style, title) of every heading: the sections literature
        names, or the parts in the score. Only to begin with: they are set by
        hand in the app."""
        if self.parts:
            seen, out = set(), []
            for a, b, k in self.parts:
                out.append((a, f"Thema {LETTERS[k]}", "Wiederholung" if k in seen else ("erste Hälfte", "zweite Hälfte")[min(k, 1)]))
                seen.add(k)
            return out
        return self.named

    def words(self, a, b):
        """Groups of 1, 2, 4 or 8 bars, about 6 s each."""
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


def instruments(heard):
    """How much each instrument stands out, every second (0..1)."""
    leads = [str(n) for n in heard["lead_names"]]
    names = [str(n) for n in heard["names"]]
    n = min(len(heard["lead"]), len(heard["presence"]))
    lanes = {w: gaussian_filter1d(heard["lead"][:n, [leads.index(s) for s in sources]].sum(1), .9) for w, sources in WINDS.items()}
    strings = gaussian_filter1d(heard["lead"][:n, leads.index("Streicher")], .9)
    ast = {label: median_filter(heard["presence"][:n, [names.index(s) for s in sources]].max(1), 3) for label, sources in FAMILIES}
    high = (ast["Geige"] + .02) / (ast["Geige"] + ast["Tiefe Streicher"] + .04)
    lanes["Geige"], lanes["Tiefe Streicher"] = strings * high, strings * (1 - high)
    lanes["Harfe"], lanes["Pauke"] = np.minimum(1, 1.5 * ast["Harfe"]), ast["Pauke"]
    return lanes, float(heard["times"][1] - heard["times"][0])


def leading(lanes, step, low, duration):
    """Stretches where one instrument stands out: (start, end, name, sure,
    solo). A guess with a number, not a fact. A violin is solo while nothing
    sounds in the bass."""
    n = len(next(iter(lanes.values())))
    smooth = {k: gaussian_filter1d(v, .8) for k, v in lanes.items()}
    thin = np.array([low[min(len(low) - 1, int(i * step * FPS))] for i in range(n)])
    thin = thin < .3 * np.median(thin)
    who = []
    for i in range(n):
        order = sorted(smooth, key=lambda k: -smooth[k][i])
        top, second = smooth[order[0]][i], smooth[order[1]][i]
        ok = top > .38 and top > 1.35 * second
        who.append((order[0], top, bool(thin[i]) and order[0] == "Geige") if ok else None)
    out, i = [], 0
    while i < n:
        if who[i] is None:
            i += 1
            continue
        j = i
        while j < n and who[j] is not None and who[j][0] == who[i][0] and who[j][2] == who[i][2]:
            j += 1
        if (j - i) * step >= 3:
            sure = float(np.mean([w[1] for w in who[i:j]]))
            wind = who[i][0] in WINDS
            out.append({"start": max(0, (i - .2) * step), "end": min(duration, (j + .2) * step), "name": who[i][0], "sure": round(sure, 2),
                        "solo": who[i][2] or (wind and sure > .6)})
        i = j
    return out


# ------------------------------------------------------------------ drawing
def word_pictures(r: Recording, edges, ref, first, labels):
    a, b = edges[0], edges[-1]
    W = max(24, (b - a) * r.px)
    x = lambda t: (np.asarray(t, float) - a) * r.px
    s, e = int(a * FPS), max(int(a * FPS) + 2, int(b * FPS))
    out = {"instrument": {"band": leader_band(r, a, b, W, x, first)}, "noten": {}}
    i0, i1 = bisect.bisect_left(r.mark_starts, a - 9), bisect.bisect_left(r.mark_starts, b + 2)
    marks = r.marks[i0:i1]
    lines = [float(x(t)) for t in edges[:-1]]
    loud = lambda t: np.clip((np.interp(t, np.arange(len(r.level)) * loudness.HOP, r.level) - ref + 20) / 24, .05, 1)
    for variant in ("noten", "stimmen"):
        c = Canvas(W, H["noten"])
        r.staff.lines(c, W, lines)
        nt.draw_voices(c, r.staff, marks, x, a, b, loud, 1.0 if variant == "noten" else 1.7, variant == "stimmen")
        if variant == "noten":
            nt.draw_notes(c, r.staff, marks, x, a, b)
        nt.timpani(c, r.rolls, r.drums, x, a, b, H["noten"], loud)
        out["noten"][variant] = c.out()
    c = Canvas(W, H["noten"])
    v = np.clip((r.local[:, s:e] + 34) / 30, 0, 1)[..., None] ** 1.2
    hue = HUE12[(np.round(np.arange(BINS_OCT * 6) / 3).astype(int)) % 12]
    c.image((PAPER * (1 - v) + hue[:, None] * v)[::-1], 0, 0, W, H["noten"])
    out["noten"]["klang"] = c.out()
    c = Canvas(W, H["rhythmus"])
    nt.rhythm(c, r.drawn, r.beats, list(edges[:-1]), x, a, b, H["rhythmus"])
    out["rhythmus"] = {"energie": c.out()}
    c = Canvas(W, H["dynamik"])
    nt.dynamics(c, np.arange(len(r.level)) * loudness.HOP, r.level - ref, x, a, b, H["dynamik"], labels["dynamik"])
    out["dynamik"] = {"laut": c.out()}
    c = Canvas(W, H["tempo"])
    nt.tempo(c, r.tempo_t, r.bpm, r.base, x, a, b, H["tempo"], labels["tempo"])
    out["tempo"] = {"kurve": c.out()}
    out["harmonie"] = {"kreis": circles(r, a, b, W, x), "uhr": clocks(r, edges, W, x)}
    sp = np.clip((r.local[:, s:e] + 34) / 32, 0, 1)
    nb = len(sp)
    sp = sp[:nb // 4 * 4].reshape(nb // 4, 4, -1).max(1)[..., None]
    hue = HUE12[(np.round(np.arange(2, nb, 4) / 3).astype(int)) % 12][:nb // 4]
    c = Canvas(W, H["streifen"])
    c.image((PAPER * (1 - sp) + hue[:, None] * sp)[::-1], 0, 0, W, H["streifen"])
    out["streifen"] = {"spektrum": c.out()}
    return out, [0, *[float(x(t)) for t in edges[1:-1]], W]


def circles(r, a, b, W, x):
    """One circle per word, or per key where it changes within."""
    c = Canvas(W, H["harmonie"])
    R = H["harmonie"] / 2 - 2
    segs = [(max(a, s), min(b, e), k, sure) for s, e, k, sure in r.keys if e > a + .05 and s < b - .05]
    # no more circles than there is room for
    while len(segs) > 1 and W / len(segs) < 2 * R + 64:
        i = int(np.argmin([q - p for p, q, _, _ in segs]))
        j = i - 1 if i else 1
        p, q = min(segs[i][0], segs[j][0]), max(segs[i][1], segs[j][1])
        segs[min(i, j)] = (p, q, *segs[j][2:])
        segs.pop(max(i, j))
    free = 0.0
    for s, e, k, sure in segs:
        cx = max(free + R + 2, float(x(s)) + R + 2)
        if cx + R > W and free > 0:
            break
        i0, i1 = np.searchsorted(r.chord_t, s - .05), np.searchsorted(r.chord_t, e - .05)
        run = [int(r.chords[i]) for i in range(i0, i1)]
        run = [q for i, q in enumerate(run) if i == 0 or q != run[i - 1]]
        room = W - cx - R - 6
        nt.circle(c, cx, H["harmonie"] / 2, R, k, sure, run[-14:], label=room > 48)
        names = [harmony.chord_name(q) for q in run]
        text, shown = "", 0
        limit = min(room, float(x(e)) - cx - R - 6) if len(segs) > 1 else room
        for nme in names:
            if len(text + "  " + nme) * 6.1 > limit:
                break
            text += ("  " if text else "") + nme
            shown += 1
        if text:
            nt.stamp(c, text + (" …" if shown < len(names) else ""), cx + R + 5, H["harmonie"] / 2 + 11, 10, MUTED, "lm")
        free = cx + R + 4
    return c.out()


def leader(l):
    return l["name"] + (" solo" if l["solo"] else "") + ("?" if l["sure"] < .5 else "")


def leader_band(r, a, b, W, x, first):
    c = Canvas(W, H["instrument"])
    for l in r.leading:
        if l["end"] > a and l["start"] < b:
            x0, x1 = x(max(l["start"], a)), x(min(l["end"], b))
            c.line([(x0, 20), (x1, 20)], INK if l["solo"] else MUTED, 2 if l["solo"] else 1)
    img = c.out()
    free_from = 0.0
    for l in r.leading:
        t = max(l["start"], a)
        if l["end"] - t > .8 and t < b and (l["start"] >= a - .05 or first):
            at = float(x(t)) + 2
            if at >= free_from:
                img = text_on(img, at, 16, leader(l), 14, INK if l["solo"] else MUTED, False, "ls")
                free_from = at + 9 * len(leader(l))
    return img


def clocks(r, edges, W, x):
    """One clock per bar (or per two, four where bars are short): twelve
    o'clock is the first beat; a dot for every attack, treble outside,
    bass inside. Equal rhythm = equal figure."""
    c = Canvas(W, H["harmonie"])
    d = float(np.median(np.diff(edges)))
    k = next((n for n in (1, 2, 4, 8) if n * d * r.px >= 58), 8)
    groups = [(edges[i], edges[min(i + k, len(edges) - 1)], min(k, len(edges) - 1 - i)) for i in range(0, len(edges) - 1, k)]
    for t0, t1, n in groups:
        if n < k and len(groups) > 1 and (t1 - t0) * r.px < 40:
            continue
        cx, cy = float(x((t0 + t1) / 2)), H["harmonie"] / 2
        c.ring(cx, cy, 22, rgb("#d6cdbf"), 1)
        for bt in r.beats[(r.beats >= t0 - .03) & (r.beats < t1 - .03)]:
            an = 2 * np.pi * (bt - t0) / (t1 - t0)
            c.line([(cx + 20 * math.sin(an), cy - 20 * math.cos(an)), (cx + 24 * math.sin(an), cy - 24 * math.cos(an))], rgb("#a89e91"), 1)
        c.line([(cx, cy - 22), (cx, cy - 28)], INK, 1.2)
        poly = []
        for t, v, _, low in r.drawn:
            if t0 - .03 <= t < t1 - .03:
                an, rad = 2 * np.pi * (t - t0) / (t1 - t0), 12 if low else 22
                px, py = cx + rad * math.sin(an), cy - rad * math.cos(an)
                if not low and v > .2:
                    poly.append((px, py))
                c.dot(px, py, 1.0 + 4.2 * v, ORANGE if low else INK)
        if len(poly) > 2:
            c.line([*poly, poly[0]], rgb("#8c8378"), 1)
    return c.out()


def strip(r: Recording, width, rows=72, band=20):
    """For the spiral: the keys on the outside, the sound below; and the
    sound alone."""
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
    for c in range(width):
        top[:, c] = nt.key_color(r.key_at((c + .5) / width * r.duration))
    return np.concatenate([top, fit(sound, width, rows - band)]), fit(sound, width, rows)


def steady(t, values, hold):
    """(time, value) where a value changes and stays for `hold` s."""
    out, last = [], None
    i = 0
    while i < len(t):
        j = i
        while j < len(t) and values[j] == values[i]:
            j += 1
        if values[i] != last and (t[min(j, len(t) - 1)] - t[i] >= hold or last is None):
            out.append((float(t[i]), values[i]))
            last = values[i]
        i = j
    return out


def labels_of(r, ref):
    t = np.arange(len(r.loud["short"])) * loudness.HOP
    short = gaussian_filter1d(r.loud["short"], 8)
    dyn = steady(t, [nt.dynamic_mark(v - ref) for v in short], 2.5)
    marks, last = [], None
    for tt, v in zip(r.tempo_t, r.bpm):
        if not np.isnan(v) and (last is None or abs(np.log(v / last)) > .12):
            marks.append((float(0 if last is None else tt), f"{r.beat_name} = {v:.0f}"))
            last = v
    return {"dynamik": dyn, "tempo": marks}


def make(args):
    path, kw = args
    import cv2
    cv2.setNumThreads(1)
    return Recording(path, **kw)


def export(Work, out: Path, ident, title, short, subtitle, recordings, note="", jobs=6):
    """`recordings`: (path, name, options of Recording)."""
    from multiprocessing import get_context
    with get_context("spawn").Pool(min(jobs, len(recordings))) as pool:
        made = pool.map(make, [(p, kw) for p, _, kw in recordings], chunksize=1)
    work = Work(out, ident, title=title, short=short, icon="music_note", group="musik", unit="s", height=330, subtitle=subtitle)
    work.m["bands"] = [{"id": i, "name": n, "height": h, "options": [{"id": o, "label": l} for o, l in opts]} for i, n, h, opts in BANDS if i != "instrument" or not made[0].solo]
    total = sum(r.duration for r in made)
    # 5 LU below the loudest passages: how far the recording was turned up falls out
    ref = float(np.percentile(np.concatenate([r.loud["short"] for r in made]), 97)) - 5
    lra, plr = np.mean([r.loud["lra"] for r in made]), np.mean([r.loud["plr"] for r in made])
    scored = made[0].parts is not None
    work.m["legend"] = [["Wort", "Eine Gruppe von Takten, etwa 6 s. Trennstelle: der Taktstrich."],
                        ["Noten", ("Aus der Partitur, an der Stelle, an der sie gespielt wurden. " if scored else "Aus der Aufnahme gehört, also geschätzt. ") + "Die waagrechte Achse ist die Zeit: Wer schneller spielt, rückt enger zusammen. Kleine graue Köpfe: klingt, gehört zu keiner Stimme."],
                        ["Stimmlinien", "Eine Linie je Stimme, Dicke = Lautstärke. Orange die oberste, dann Blau und Grün, Violett der Bass." if made[0].staff and not scored else "Eine Linie je Stimme der Partitur, Dicke = Lautstärke. Von oben nach unten: Orange, Blau, Grün, Violett."],
                        ["Rhythmus", "Jeder Anschlag, oben die hohen, unten (orange) die tiefen. Größe und Schwärze = Energie (wie steil, wie regelmäßig, wie laut), Form = Schärfe: ein Keil ist hart, eine Welle weich. Derselbe Maßstab für alle Stücke. Striche unten: Schläge, dick auf der Eins."],
                        ["Dynamik", f"Lautheit nach EBU R 128, gegen die lautesten Stellen des Werks; das Aussteuern der Aufnahme fällt so heraus. Zeichen gemessen, nicht aus der Partitur. Diese Aufnahme: Umfang {lra:.0f} LU, Spitzen {plr:.0f} dB über der Lautheit" + (", also kaum komprimiert." if plr > 14 else ", also stark komprimiert: Laut und leise sind näher beieinander als gespielt.")],
                        ["Tempo", "Blaue Kurve gegen das Grundtempo (graue Linie): oben schneller. Ohne Puls (Fermate, Wirbel) keine Kurve. " + ("Aus der Partitur, an den gespielten Stellen." if scored else "Geschätzt; Zählzeit kann die halbe oder doppelte sein.")],
                        ["Harmonie", "Quintenkreis, C oben: außen Dur, innen Moll. Ausgefüllt: die erkannte Tonart, blass: verwandte. Die Linie ist der Weg der Akkorde, der dicke Punkt der letzte. Mit „?“ unsicher. " + ("Aus der Partitur berechnet." if scored else "Aus der Aufnahme geschätzt.")],
                        ["Streifen", "Spektrum je Moment; Farbe = Ort im Quintenzirkel."]]
    if not made[0].solo:
        work.m["legend"].insert(1, ["Instrument", "Wer das Hauptthema spielt, nach Hauptstimme (Gotham u. a.), an den gefundenen Takten." if any(r.voices_of for r in made) else "Was am deutlichsten führt, geschätzt; mit „?“ unsicher. Die Bläser erkennt ein eigenes kleines Modell (gelernt an MusicNet und Einzeltönen); Oboe und Klarinette verwechselt es noch öfter."])
    if any(r.rolls or r.drums for r in made):
        work.m["legend"].insert(4, ["Pauke", "Ein Kessel mit „tr“ und Welle: ein Wirbel, so hoch wie laut. Ein Kessel allein: ein Schlag. Nur wo sie deutlich zu hören ist."])
    if note:
        work.m["legend"].append(["Form", note])
    t0, leads, keys_out, headings = 0.0, [], [], []
    for k, (r, (path, name, _)) in enumerate(zip(made, recordings)):
        off = t0
        t0 += r.duration
        r.off = off
        r.drawn = r.energies(ref)
        work.chapter(name, off, off + r.duration)
        work.m["chapters"][-1]["about"] = r.about()
        target = work.dir / path.name
        if not target.exists():
            os.link(path, target)
        work.m["audio"].append({"file": path.name, "start": off, "end": off + r.duration})
        headings.extend({"start": off + s, "style": style, "title": text} for s, style, text in r.headings)
        labels = labels_of(r, ref)
        cuts = sorted({h[0] for h in r.headings} | {0.0})
        for g, (a, b) in enumerate(zip(cuts, [*cuts[1:], r.duration])):
            work.paragraph(off + a)
            for i, edges in enumerate(r.words(a, b)):
                lead = [l for l in r.leading if l["start"] < edges[-1] and l["end"] > edges[0]]
                ks = list(dict.fromkeys(harmony.name(r.key_at(t)) for t in np.arange(edges[0] + .2, edges[-1], 1.0)))
                info = ", ".join([*ks, *dict.fromkeys(leader(l) for l in lead)])
                work.word(off + edges[0], off + edges[-1], word_pictures(r, edges, ref, i == 0, labels), f"{len(edges) - 1} Takt" + ("e" if len(edges) > 2 else ""), info, key="noten")
        for l in r.leading:
            leads.append({**l, "start": off + l["start"], "end": off + l["end"], "chapter": k})
        for a, b, key, _ in r.keys:
            keys_out.append({"start": off + a, "end": off + min(b, r.duration), "name": harmony.name(key), "color": "#%02x%02x%02x" % tuple(int(v) for v in nt.key_color(key))})
        print(f"   {name}: {r.about()}; {' | '.join(f'{int(h[0]) // 60}:{int(h[0]) % 60:02d} {h[1]} {h[2]}'.strip() for h in r.headings)}" + (f"; Noten im Median {r.fit['median']:.0f} ms daneben, {r.fit['in100']:.0%} gehört" if scored else ""), flush=True)
    work.m["length"] = total
    columns = 900
    lanes = {n: np.zeros(columns) for n in made[0].lanes}
    loud, speed = np.zeros(columns), np.zeros(columns)
    for r in made:
        c0, c1 = int(r.off / total * columns), int(math.ceil((r.off + r.duration) / total * columns))
        for c in range(c0, min(c1, columns)):
            t = min(max(0, (c + .5) / columns * total - r.off), r.duration - .1)
            w = total / columns / 2
            for n, v in r.lanes.items():
                lanes[n][c] = v[max(0, int((t - w) / r.lane_step)):int((t + w) / r.lane_step) + 1].mean()
            lv = r.level[max(0, int((t - w) / loudness.HOP)):int((t + w) / loudness.HOP) + 1]
            loud[c] = np.clip((lv.max() - ref + 28) / 36, 0, 1) ** 1.25 if len(lv) else 0
            ok = ~np.isnan(r.bpm)
            speed[c] = np.interp(t, r.tempo_t[ok], r.bpm[ok])
    keep = [] if made[0].solo else [n for n in lanes if np.percentile(lanes[n], 97) > .25]
    lo, hi = np.percentile(speed, 2), np.percentile(speed, 98)
    work.m["form"] = {"headings": headings, "leading": leads, "loudness": [round(float(v), 3) for v in loud], "keys": keys_out,
                      "tempo": [round(float(v), 3) for v in np.clip((np.log(speed) - np.log(lo * .94)) / np.log(hi * 1.06 / (lo * .94)), 0, 1)], "tempoRange": f"{lo:.0f}–{hi:.0f}",
                      "lanes": [{"name": n, "values": [round(float(min(1, v)), 2) for v in lanes[n]]} for n in keep]}
    strips = [strip(r, max(1, round(9000 * r.duration / total))) for r in made]
    tone = np.concatenate([s[0] for s in strips], 1)
    work.spiral("tonart", "Tonart und Klang", "equal", spiral_of(tone))
    plain = tone.copy()
    plain[:20] = rgb("#ddd5c9")  # here the app draws the headings
    work.spiral("aufbau", "Aufbau und Klang", "equal", spiral_of(plain), themes=True)
    work.spiral("klang", "Nur Klang", "equal", spiral_of(np.concatenate([s[1] for s in strips], 1)))
    return work.done()


PIECES = {
    "bergkoenig": ("bergkoenig", "Grieg: In der Halle des Bergkönigs", "Grieg, Bergkönig", "Musopen (gemeinfrei). Ein Thema, immer wieder, immer schneller.", ["Alla marcia"]),
    "morgenstimmung": ("morgenstimmung", "Grieg: Morgenstimmung", "Grieg, Morgenstimmung", "Musopen (gemeinfrei). Beginnt mit Flöte und Oboe im Wechsel.", ["Allegretto pastorale"]),
    "steppe": ("steppe", "Borodin: Eine Steppenskizze aus Mittelasien", "Borodin, Steppe", "Musopen (gemeinfrei). Ein russisches und ein orientalisches Thema, am Ende beide zugleich.", ["Allegretto con moto"]),
    "moldau": ("moldau", "Smetana: Die Moldau", "Smetana, Moldau", "Musopen (gemeinfrei). Das Flussthema kehrt wieder, dazwischen Jagd, Hochzeit, Mondschein, Stromschnellen.", ["Vltava"]),
    "fruehling": ("fruehling", "Vivaldi: Der Frühling", "Vivaldi, Frühling", "John Harrison, Wichita State University Chamber Players (CC BY-SA 3.0). Ritornell im Wechsel mit der Solo-Geige.", ["I. Allegro", "II. Largo", "III. Allegro pastorale"]),
    "rondo": ("rondo", "Schubert: Rondo aus der Sonate A-Dur D 959", "Schubert, Rondo", "Musopen (gemeinfrei). Ein Rondo: Das Hauptthema kehrt immer wieder.", ["Rondo. Allegretto"]),
    "serkin": ("schubert-d959-serkin", "Schubert: Sonate A-Dur D 959, Rudolf Serkin", "Schubert, D 959 (Serkin)", "Schallplatte von 1966, Digitalisat auf archive.org; vermutlich geschützt, nur zum eigenen Gebrauch.", ["I. Allegro", "II. Andantino", "III. Scherzo: Allegro vivace", "IV. Rondo: Allegretto"]),
    "musik": ("eroica", "Beethoven, Sinfonie Nr. 3 „Eroica“", "Beethoven, Eroica", "Aufnahme Musopen (gemeinfrei), archive.org. Vier Sätze, 48 Minuten.", ["I. Allegro con brio", "II. Marcia funebre: Adagio assai", "III. Scherzo: Allegro vivace", "IV. Finale: Allegro molto"]),
}



VARIATIONS = {3: "Kanon im Einklang", 6: "Kanon in der Sekunde", 9: "Kanon in der Terz", 10: "Fughetta", 12: "Kanon in der Quarte", 15: "Kanon in der Quinte", 16: "Ouvertüre",
              18: "Kanon in der Sexte", 21: "Kanon in der Septime", 24: "Kanon in der Oktave", 27: "Kanon in der None", 30: "Quodlibet"}


def goldberg(data, out, Work):
    tsv = sorted((data / "goldberg/abgeleitet/noten").glob("*.tsv"))
    tsv = [tsv[0], *tsv[2:], tsv[1]]
    files = sorted((data / "goldberg/roh").glob("*.mp3"))
    rec = []
    for i, (p, s) in enumerate(zip(files, tsv, strict=True)):
        name = "Aria" if i == 0 else "Aria da capo" if i == 31 else f"Variation {i}" + (f", {VARIATIONS[i]}" if i in VARIATIONS else "")
        source = (data / f"goldberg/noten/lilypond/includes/{s.stem}-parts.ily").read_text()
        rec.append((p, name, {"written": s, "metre": re.search(r"\\time (\d+/\d+)", source)[1], "solo": "Klavier"}))
    return export(Work, out, "goldberg", "Bach: Goldberg-Variationen", "Bach, Goldberg",
                  "Kimiko Ishizaka, The Open Goldberg Variations (CC0). Noten: Knute Snortum (CC BY-SA 4.0), auf Grundlage der Open-Goldberg-Ausgabe.", rec,
                  "A und B mit ihren Wiederholungen: aus der Partitur; welche gespielt wurden, aus der Aufnahme.", jobs=10)


def piece(ident, data, out, Work):
    if ident == "goldberg":
        return goldberg(data, out, Work)
    folder, title, short, subtitle, names = PIECES[ident]
    files = sorted((data / folder / "roh").glob("*.mp3"))
    known = forms.FORMS.get(ident, [None] * len(files))
    note = forms.ORDER.get(ident, "")
    if any(known):
        sources = dict.fromkeys("Hauptstimme / OpenScore Orchestra (Gotham u. a., CC BY-SA): Themen und wer sie spielt; große Teile nach Wikipedia" if f == "hauptstimme" else f[0] for f in known if f)
        note = "Nach " + "; ".join(sources) + ". Wie viele Takte es sind, steht in der Partitur; wo sie in der Aufnahme liegen, ist gesucht."
    rec = [(p, n, {"form": f, "movement": k + 1, "home": forms.HOME.get(ident), "solo": "Klavier" if ident in ("rondo", "serkin") else None}) for k, (p, n, f) in enumerate(zip(files, names, known, strict=True))]
    return export(Work, out, ident, title, short, subtitle, rec, note)


ALL = ["goldberg", *PIECES]
