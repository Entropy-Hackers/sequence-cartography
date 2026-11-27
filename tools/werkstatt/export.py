"""Whole sequences of other data than film, as the app's projects
show them: one folder per sequence with word pictures, the spiral, its icon
and a manifest.json.

    python -I export.py DATA_DIR OUT_DIR [goldberg ... genom lambda ... ekg ekg-100 ... higgs | icons]

DATA_DIR is data/sequenzen: one folder per sequence (roh, noten, texte,
abgeleitet). OUT_DIR is data/beispiele/werkstatt; from there
`python -m seqcarto_api.importer` reads a sequence into a project.
Environment: requirements.txt. Music is listened to first (listen.py; minutes
per piece, kept beside the recording).

manifest.json -- positions are in the sequence's own unit and run from 0 to
`length`; within a word, position is linear along its picture:

    words       start, end, width, breaks (x of every place a line may
                divide it), picture per band and option, paragraph, label, stretch
    paragraphs  start, label
    chapters    start, end, title
    spirals     equal  = the app's own (equal time = equal length)
                period = one winding per period
                plain  = only a picture
    form        music: headings (style, title; set by hand in the app), keys,
                 leading instruments, loudness and tempo over the whole piece
"""

from __future__ import annotations

import csv
import gzip
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import genomes  # noqa: E402
import music  # noqa: E402
from pictures import *  # noqa: E402,F403


def hexa(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core/src"))
from seqcarto_core.kinds import IDS as KINDS  # noqa: E402

# which project shows it (core/src/seqcarto_core/kinds.py)
KIND = {"musik": "music", "genom": "genetics", "ekg": "ecg", "gravitationswelle": "gravitational_wave", "exoplanet": "star", "cern": "particles"}
assert set(KIND.values()) <= set(KINDS), "a kind seqcarto_core does not know"
ICON = 288  # px


BANDS = [{"id": i, "name": n, "height": h, "options": [{"id": "bild", "label": "Bild"}]} for i, n, h in (("key", "Schlüsselbild", KEY), ("glyph", "Kleine Bilder", GLYPH), ("strip", "Streifen", STRIP))]


class Work:
    def __init__(self, out: Path, ident: str, **about):
        self.dir = out / ident
        self.dir.mkdir(parents=True, exist_ok=True)
        self.written = {"manifest.json"}
        self.m = {"id": ident, "version": int(time.time()), "group": ident, "chapters": [], "paragraphs": [], "words": [], "spirals": [],
                  "legend": [], "key": [], "audio": [], "bands": [dict(b) for b in BANDS], **about}

    def picture(self, name, img, quality=90):
        a = np.clip(img, 0, 255).astype(np.uint8)
        a = a[..., [2, 1, 0, 3]] if a.shape[2] == 4 else a[..., ::-1]
        cv2.imwrite(str(self.dir / name), a, [cv2.IMWRITE_WEBP_QUALITY, quality])
        self.written.add(name)
        return name

    def chapter(self, title, start, end):
        self.m["chapters"].append({"title": title, "start": float(start), "end": float(end)})

    def paragraph(self, start, label=""):
        self.m["paragraphs"].append({"start": float(start), "label": label})

    def word(self, start, end, picture, label="", info="", stretch=1.0, key="key"):
        imgs, breaks = picture
        if not isinstance(imgs, dict):  # one picture with the three usual bands
            imgs = {"key": {"bild": imgs[:KEY]}, "glyph": {"bild": imgs[KEY:KEY + GLYPH]}, "strip": {"bild": imgs[KEY + GLYPH:]}}
        i = len(self.m["words"])
        files = {f"{band}-{option}": self.picture(f"w{i:04d}-{band}-{option}.webp", img) for band, options in imgs.items() for option, img in options.items()}
        w = imgs[key][next(iter(imgs[key]))].shape[1]
        cuts = sorted({round(float(b) / breaks[-1] * w) for b in breaks} | {0, w})
        self.m["words"].append({"start": float(start), "end": float(end), "width": w, "breaks": cuts, "files": files,
                                "paragraph": len(self.m["paragraphs"]) - 1, "label": label, "info": info, "stretch": stretch})

    def spiral(self, ident, label, kind, img, **more):
        self.m["spirals"].append({"id": ident, "label": label, "kind": kind, "file": self.picture(f"spirale-{ident}.webp", img, 88), **more})

    def icon(self):
        """The spiral as a small picture, chapters cut in as spaces."""
        first = self.m["spirals"][0]
        img = cv2.imread(str(self.dir / first["file"]), cv2.IMREAD_UNCHANGED).astype(float)
        if img.shape[2] == 3:
            img = np.dstack([img, np.full(img.shape[:2], 255.0)])
        if first["kind"] == "equal" and not first.get("bare"):
            s = img.shape[0] / icon.SIZE
            starts = sorted({c["start"] / self.m["length"] for c in self.m["chapters"][1:]})
            track = math.pi * icon.TURNS * (icon.OUTER_RADIUS + icon.INNER_RADIUS)
            for a, t, b in zip([0, *starts], starts, [*starts[1:], 1]):
                width = min(11, .6 * track * min(t - a, b - t))
                x, y = icon.spiral_point(t)
                dx, dy = x - icon.SIZE / 2, y - icon.SIZE / 2
                r, reach = math.hypot(dx, dy), icon.BAND / 2 + 1
                ends = [(int((icon.SIZE / 2 + dx * (r + k) / r) * s), int((icon.SIZE / 2 + dy * (r + k) / r) * s)) for k in (-reach, reach)]
                hole = np.zeros(img.shape[:2], np.uint8)
                cv2.line(hole, *ends, 255, max(1, round(width * s)))
                img[hole > 0, 3] = 0
        img[..., :3] *= img[..., 3:] / 255  # no colour creeps in from outside the track
        if first["kind"] == "equal":  # fitted into the square, as the app shows it (spiral.ts spiralBox)
            k = img.shape[0] / icon.SIZE
            ts = np.linspace(0, 1, 4001)
            r = np.sqrt(icon.OUTER_RADIUS ** 2 - (icon.OUTER_RADIUS ** 2 - icon.INNER_RADIUS ** 2) * ts)
            a = 2 * np.pi * icon.TURNS * (icon.OUTER_RADIUS - r) / (icon.OUTER_RADIUS - icon.INNER_RADIUS)
            xs, ys = icon.SIZE / 2 + (r + icon.BAND / 2) * np.sin(a), icon.SIZE / 2 - (r + icon.BAND / 2) * np.cos(a)
            img = img[int(ys.min() * k):int(np.ceil(ys.max() * k)), int(xs.min() * k):int(np.ceil(xs.max() * k))]
        small = cv2.resize(img, (ICON, ICON), interpolation=cv2.INTER_AREA)
        small[..., :3] /= np.maximum(small[..., 3:] / 255, 1e-3)
        cv2.imwrite(str(self.dir / "icon.webp"), np.clip(small, 0, 255).astype(np.uint8), [cv2.IMWRITE_WEBP_QUALITY, 90])
        self.written.add("icon.webp")

    def done(self):
        self.icon()
        self.m["kind"] = KIND[self.m["group"]]
        for p in self.dir.iterdir():  # of an earlier run
            if p.name not in self.written and p.suffix in (".webp",):
                p.unlink()
        (self.dir / "manifest.json").write_text(json.dumps(self.m, ensure_ascii=False))
        size = sum(p.stat().st_size for p in self.dir.iterdir()) / 1e6
        print(f"{self.m['id']}: {len(self.m['words'])} Wörter, {len(self.m['paragraphs'])} Absätze, {len(self.m['chapters'])} Kapitel, {size:.0f} MB", flush=True)
        return self.m


# ---------------------------------------------------------------------- ECG
VIOLET = rgb("#7a4fb5")
# annotation code -> (class, colour)
BEAT = {**{c: (0, BLUE) for c in (1, 2, 3, 11, 34)}, **{c: (1, ORANGE) for c in (5, 6, 10, 31, 41)}, **{c: (2, AQUA) for c in (4, 7, 8, 9)}, **{c: (3, VIOLET) for c in (12, 38)}, 13: (0, MUTED)}
BEAT_NAME = [("normaler Schlag", BLUE), ("Extraschlag der Kammer", ORANGE), ("Extraschlag des Vorhofs", AQUA), ("Schlag vom Schrittmacher", VIOLET)]
RHYTHM = {"(N": "Normal", "(B": "Bigeminus", "(T": "Trigeminus", "(AFIB": "Vorhofflimmern", "(AFL": "Vorhofflattern", "(VFL": "Kammerflattern", "(VT": "Kammertachykardie", "(SVTA": "Schnelle Schläge vom Vorhof",
          "(SBR": "Langsamer Sinusrhythmus", "(P": "Schrittmacher", "(NOD": "Rhythmus vom AV-Knoten", "(IVR": "Kammerrhythmus", "(AB": "Bigeminus vom Vorhof", "(BII": "Block 2. Grades", "(PREX": "Vorerregung"}
ECG = {"ekg": ("119", "EKG: ein Herz, 30 Minuten", "Aufzeichnung 119"), "ekg-100": ("100", "EKG: ein ruhiges Herz", "Aufzeichnung 100"), "ekg-104": ("104", "EKG: Herz mit Schrittmacher", "Aufzeichnung 104"),
       "ekg-202": ("202", "EKG: Vorhofflimmern", "Aufzeichnung 202"), "ekg-207": ("207", "EKG: Kammerflattern", "Aufzeichnung 207"), "ekg-222": ("222", "EKG: Flimmern kommt und geht", "Aufzeichnung 222"), "ekg-232": ("232", "EKG: kranker Sinusknoten", "Aufzeichnung 232")}


def ekg(ident: str, data: Path, out: Path):
    from scipy.ndimage import median_filter
    record, title, label = ECG[ident]
    fs, px = 360, 150
    base = data / ident / f"roh/mitdb-{record}"
    sig, ann = read_mitdb(base)
    leads = [ln.split()[-1] for ln in base.with_suffix(".hea").read_text().splitlines()[1:3]]
    total = sig.shape[1]
    sig = np.stack([s - median_filter(s[::6], 121).repeat(6)[:len(s)] for s in np.pad(sig, ((0, 0), (0, 6 - total % 6)), mode="edge")])
    beats = [(t, c) for t, c, _ in ann if c in BEAT]
    rhythm = [(t, aux) for t, c, aux in ann if aux.startswith("(")]
    times = np.array([t for t, _ in beats])
    count = [sum(BEAT[c][0] == k for _, c in beats) for k in range(4)]
    said = [f"{n:,} {w}".replace(",", " ") for n, w in zip(count, ("normale Schläge", "Extraschläge der Kammer", "Extraschläge des Vorhofs", "Schläge vom Schrittmacher")) if n]
    work = Work(out, ident, title=title, short=label, group="ekg", icon="monitor_heart", unit="s", height=110, length=total / fs,
                subtitle=f"MIT-BIH Arrhythmia Database, {label} (PhysioNet). {', '.join(said)}, von Ärzten annotiert.")
    work.m["legend"] = [["Wort", "Schläge bis zum nächsten Extraschlag, höchstens fünf. Trennstelle: zwischen zwei Schlägen."],
                        ["Absatz", "Der ärztlich annotierte Rhythmus. Bigeminus: jeder zweite Schlag ist ein Extraschlag, Trigeminus: jeder dritte."],
                        ["Kapitel", "Fünf Minuten."],
                        ["Schlüsselbild", f"Die Herzstromkurve, Ableitung {leads[0]} kräftig, {leads[1]} dünn."],
                        ["Kleine Bilder", "Phasenbild je Schlag: Spannung gegen Spannung 40 ms später."],
                        ["Streifen", "Beide Ableitungen als Farbe: orange positiv, blau negativ."]]
    work.m["key"] = [[hexa(c), n] for (n, c), k in zip(BEAT_NAME, count) if k]

    def edge(i):
        if i <= 0:
            return 0
        return total if i >= len(beats) else int(times[i] - .36 * (times[i] - times[i - 1]))

    marks = {}
    for t, r in rhythm:
        marks.setdefault(int(np.searchsorted(times, t - 40)), RHYTHM.get(r, r.strip("(")))
    chapter_at = {int(np.searchsorted(times, m * 300 * fs)) for m in range(6)}
    group, current = [], ""
    work.paragraph(0, marks.get(0, ""))

    def flush():
        if group:
            s, e = edge(group[0]), edge(group[-1] + 1)
            word = ecg_word(sig, beats, group, edge, fs, px, lambda c: BEAT[c][1])
            last = BEAT[beats[group[-1]][1]][0]
            work.word(s / fs, e / fs, word, f"{len(group)} {'Schlag' if len(group) == 1 else 'Schläge'}", "mit Extraschlag am Ende" if last in (1, 2) else "")
            group.clear()

    for i in range(len(beats)):
        if i and (i in marks or i in chapter_at):
            flush()
            current = marks.get(i, current)
            work.paragraph(edge(i) / fs, current)
        current = marks.get(i, current)
        group.append(i)
        kind = BEAT[beats[i][1]][0]
        if kind in (1, 2) and (i + 1 == len(beats) or BEAT[beats[i + 1][1]][0] != kind) or len(group) == 5:
            flush()
    flush()
    bounds = sorted(edge(i) / fs for i in chapter_at) + [total / fs]
    for k, (a, b) in enumerate(zip(bounds[:-1], bounds[1:])):
        work.chapter(f"Minute {k * 5} bis {k * 5 + 5}", a, b)
    W, Hs = 10000, 56
    strip = np.empty((Hs, W, 3))
    strip[:] = TRACK
    for i, (t, c) in enumerate(beats[:-1]):
        x0 = int(t / total * W)
        x1 = max(x0 + 1, int(times[i + 1] / total * W) - 1)
        h = int(np.clip((times[i + 1] - t) / fs / 1.6, .1, 1) * Hs)
        strip[Hs - h:, x0:x1] = BEAT[c][1]
    work.spiral("zeit", "30 Minuten, ein Strich je Schlag", "equal", spiral_of(strip))
    return work.done()


# ------------------------------------------------------- gravitational wave
# file, title, label, about, seconds into the file or None (loudest), shown from/to around it, how much wider, Q, pitch range, what it is
WAVES = {
    "gravitationswelle": ("gravitationswelle/roh/GW150914-H1.txt.gz", "Gravitationswelle GW150914", "GW150914", "LIGO Hanford, 14. September 2015.", None, (.20, .045), 12.5, 7, (28, 420), "zwei Schwarze Löcher verschmelzen"),
    "gw170814": ("gw170814/roh/L-L1_GWOSC_4KHZ_R1-1186741846-32.txt.gz", "Gravitationswelle GW170814", "GW170814", "LIGO Livingston, 14. August 2017: 31 und 25 Sonnenmassen, die erste mit drei Detektoren gesehene.", 15.5, (.22, .045), 12.5, 7, (28, 420), "zwei Schwarze Löcher verschmelzen"),
    "gw170817": ("gw170817/roh/H-H1_GWOSC_4KHZ_R1-1187008867-32.txt.gz", "Gravitationswelle GW170817", "GW170817", "LIGO Hanford, 17. August 2017: zwei Neutronensterne. Der Ton steigt länger als zehn Sekunden.", 15.43, (4.0, .06), 2, 24, (30, 500), "zwei Neutronensterne umkreisen sich immer schneller"),
    "gw190521": ("gw190521/roh/L-L1_GWOSC_4KHZ_R1-1242442952-32.txt.gz", "Gravitationswelle GW190521", "GW190521", "LIGO Livingston, 21. Mai 2019: 98 und 57 Sonnenmassen. So schwer, dass nur wenige Schwingungen hörbar sind.", 15.4, (.14, .08), 12.5, 5, (22, 300), "zwei sehr schwere Schwarze Löcher verschmelzen"),
}


def gw(ident: str, data: Path, out: Path):
    from scipy.io import wavfile
    from scipy.signal import resample, welch
    file, title, label, about, at, (before, after), wider, q, (low, high), what = WAVES[ident]
    with gzip.open(data / file, "rt") as fh:
        x = np.array([float(ln) for ln in fh if ln.strip() and not ln.startswith("#")])
    fs, n = 4096, len(x)
    win, ramp = np.ones(n), np.hanning(fs)
    win[:fs // 2], win[-fs // 2:] = ramp[:fs // 2], ramp[-fs // 2:]
    X, f = np.fft.rfft((x - x.mean()) * win), np.fft.rfftfreq(n, 1 / fs)
    pf, psd = welch(x, fs, nperseg=4 * fs, average="median")
    Xw = X / np.sqrt(np.interp(f, pf, psd) * fs / 2)
    white = np.fft.irfft(Xw * ((f > max(low, 20) + 7) & (f < (350 if high < 500 else 600))), n)
    white /= np.std(white[2 * fs:-2 * fs])
    freqs = np.geomspace(low, high, 72)
    E = np.empty((72, n // 8))
    for i, f0 in enumerate(freqs):
        full = np.zeros(n, complex)
        full[:len(Xw)] = Xw * np.exp(-((f - f0) / (f0 / q)) ** 2)
        e = (np.abs(np.fft.ifft(full)) ** 2)[::8]
        E[i] = e / np.median(e[fs // 4:-fs // 4])
    if before > 1:  # long and faint: the same shades from less energy
        E = (E - 2) * 30 / 14 + 2
    reach = (12, 19) if at is None else (at - .12, at + .12)
    inner = (np.arange(n) > reach[0] * fs) & (np.arange(n) < reach[1] * fs)
    peak = np.argmax(np.where(inner, np.abs(white), 0)) / fs if before < 1 else at
    trim, length = 2, n / fs - 4  # the whitening rings at both ends
    work = Work(out, ident, title=title, short=label, group="gravitationswelle", icon="waves", unit="s", height=118, length=length,
                subtitle=f"{about} 32 Sekunden mit 4096 Messungen je Sekunde (GWOSC, CC BY 4.0); gezeigt 28 s ohne die Ränder.")
    shown = f"{before + after:.2f}".rstrip("0").replace(".", ",")
    factor = f"{wider:g}".replace(".", ",")
    work.m["legend"] = [["Wort", "Eine Sekunde, oder das Ereignis. Dessen Grenzen liegen hier fest."],
                        ["Dehnung", f"Das Ereignis dauert {shown} s und ist {factor}-fach gedehnt. Wort anklicken und den Regler „Dehnung dieses Worts“ auf {f'{1 / wider:.2f}'.replace('.', ',')} ziehen: So groß ist es im Maßstab der anderen."],
                        ["Schlüsselbild", f"Energie über Zeit und Tonhöhe ({low}–{high} Hz) als Schatten, darüber die Schwingung, vom Rauschgrund bereinigt."],
                        ["Kleine Bilder", "Phasenbild: Schwingung gegen Schwingung 3 ms später. Rauschen bleibt ein Knäuel, das Signal öffnet sich."],
                        ["Streifen", "Energie je Frequenz."],
                        ["Ton", "Die bereinigte Schwingung selbst, hörbar gemacht. Kopfhörer: es ist tief."]]
    ev0, ev1 = peak - before, peak + after
    edges = [t for t in range(trim, trim + int(length) + 1) if t <= ev0 - .4 or t >= ev1 + .4]
    edges = sorted([*edges, ev0, ev1])
    marks = {trim: "Rauschen", ev0: "Ereignis", ev1: "Rauschen"}
    for a, b in zip(edges[:-1], edges[1:]):
        if a in marks:
            work.paragraph(a - trim, marks[a])
        if a == ev0:
            work.word(a - trim, b - trim, gw_word(white, E, fs, a, b, 700 * wider), "Ereignis", f"{what}; {factor}-fach gedehnt")
        else:
            work.word(a - trim, b - trim, gw_word(white, E, fs, a, b, 700), "Rauschen")
    work.chapter("Davor", 0, ev0 - trim)
    work.chapter("Das Ereignis", ev0 - trim, ev1 - trim)
    work.chapter("Danach", ev1 - trim, length)
    v = np.clip((E[:, trim * fs // 8:-trim * fs // 8] - 3) / 28, 0, 1) ** .6
    work.spiral("zeit", "28 Sekunden", "equal", spiral_of(fit(heat(v, INK, TRACK)[::-1], 9000, 56)), bare=True)  # a space would be as wide as the event
    sound = resample(white[trim * fs:-trim * fs], int(length * 16384))
    wavfile.write(work.dir / "ton.wav", 16384, (np.clip(sound / 10, -1, 1) * 32000).astype(np.int16))
    work.m["audio"] = [{"file": "ton.wav", "start": 0, "end": length}]
    return work.done()


# -------------------------------------------------------------- light curve
# title, label, about, period (days) to look around, pulsating
STARS = {
    "exoplanet": ("Ein Planet umkreist seinen Stern", "HAT-P-7", "HAT-P-7", 2.204735, False),
    "tres-2": ("Der dunkelste Planet", "TrES-2", "TrES-2, einem Planeten, der kaum Licht zurückwirft", 2.4706, False),
    "hat-p-11": ("Ein Planet so groß wie Neptun", "HAT-P-11", "HAT-P-11; die langsamen Schwankungen durch Sternflecken sind abgezogen", 4.8878, False),
    "rr-lyrae": ("Ein Stern atmet", "RR Lyrae", "RR Lyrae, der heller und dunkler wird", 0.56686, True),
}


def around(T, F, guess, dips):
    """The period, and when the dip (or the light's rise) is, from the data."""
    best = (-1, guess, 0.0)
    for p in guess * (1 + np.linspace(-.004, .004, 801)):
        ph = (T / p) % 1
        order = np.argsort(ph)
        bins = np.array_split(F[order], 160)
        means = np.array([b.mean() for b in bins])
        score = means.var()
        if score > best[0]:
            best = (score, p, ((np.argmin(means) if dips else np.argmax(means)) + .5) / 160 * p)
    return best[1], best[2]


def stars(ident: str, data: Path, out: Path):
    from astropy.io import fits
    title, label, about, guess, pulsating = STARS[ident]
    raw = []
    for p in sorted((data / ident / "roh").glob("*_llc.fits")):
        with fits.open(p) as h:
            t, fl = np.array(h[1].data["TIME"], float), np.array(h[1].data["SAP_FLUX" if pulsating else "PDCSAP_FLUX"], float)
            quarter = h[0].header.get("QUARTER")
        ok = np.isfinite(t) & np.isfinite(fl)
        raw.append((quarter, t[ok], fl[ok] / np.median(fl[ok])))
    if ident == "exoplanet":
        period, t0 = 2.204735, 2454954.357462 - 2454833
    else:
        flat = [(f - np.array([np.median(f[np.abs(t - x) < guess]) for x in t])) for _, t, f in raw]
        period, t0 = around(np.concatenate([t for _, t, _ in raw]), np.concatenate(flat), guess, not pulsating)
    T, F, quarters = [], [], []
    for quarter, t, fl in raw:
        calm = np.abs(((t - t0) / period + .25) % 1 - .25) > (-1 if pulsating else .025 if ident == "hat-p-11" else .05)
        if ident == "hat-p-11":  # the star's own light changes as fast as days
            trend = np.array([np.polyval(np.polyfit(t[near] - x, fl[near], 2), 0) if (near := calm & (np.abs(t - x) < .8)).sum() > 12 else np.median(fl) for x in t])
        else:
            trend = np.array([np.median(fl[calm & (np.abs(t - x) < period * (3 if pulsating else 1.5))]) for x in t])
        T.append(t)
        F.append((fl / trend - 1) * 1e6)
        quarters.append((quarter, t[0]))
    T, F = np.concatenate(T), np.concatenate(F)
    cyc = (T - t0) / period + .25
    k0, k1 = int(np.floor(cyc.min())), int(np.ceil(cyc.max()))
    depth = float(np.ptp(np.percentile(F, [1, 99]))) if pulsating else -np.median(F[np.abs(cyc % 1 - .25) < .015])
    days = f"{period:.4f}".replace(".", ",")
    share = f"{depth / 1e4:.2f}".replace(".", ",")
    unit = "Schwingung" if pulsating else "Umlauf"
    work = Work(out, ident, title=title, short=label, group="exoplanet", icon="public", unit=unit, height=110, length=k1 - k0,
                subtitle=f"Kepler-Lichtkurve von {about} (MAST, CC0), ein Messwert je 30 min. "
                + (f"Eine Schwingung dauert {days} Tage; die Helligkeit ändert sich um {depth / 1e4:.0f} %." if pulsating else f"Ein Umlauf dauert {days} Tage. Der Planet verdeckt {share} % des Lichts."))
    named = " bis ".join(dict.fromkeys(f"Q{q}" for q in (quarters[0][0], quarters[-1][0])))
    work.m["legend"] = [["Wort", "Eine Schwingung des Sterns."], ["Kapitel", f"Messabschnitt des Teleskops ({named})."], ["Schlüsselbild", "Helligkeit."], ["Kleine Bilder", "Wie schnell sie sich ändert: oben heller werdend."],
                        ["Streifen", "Helligkeit als Farbe."], ["Spirale", "Mit einer Windung je Schwingung fällt Gleiches auf Gleiches. Wandernde Ränder zeigen, dass sich die Schwingung selbst langsam ändert (Blaschko-Effekt)."]] if pulsating else [
                        ["Wort", "Ein Umlauf des Planeten."], ["Kapitel", f"Messabschnitt des Teleskops ({named})."],
                        ["Schlüsselbild", "Helligkeit; der tiefe Einbruch ist der Vorübergang vor dem Stern."],
                        ["Kleine Bilder", "Dieselbe Kurve, 15-fach vergrößert: das Licht des Planeten selbst, mit Phasen wie der Mond. Bei 3/4 des Wortes verschwindet er hinter dem Stern." if ident == "exoplanet" else "Dieselbe Kurve, 15-fach vergrößert."],
                        ["Streifen", "Helligkeit als Farbe, vergrößert."],
                        ["Spirale", "Mit einer Windung je Umlauf fällt Gleiches auf Gleiches."]]
    work.m["key"] = [[hexa(ORANGE), "heller als im Mittel"], [hexa(BLUE), "dunkler"], *([] if pulsating else [[hexa(INK), "Vorübergang"]]), [hexa(GRID), "keine Messung"]]
    first = [0, *[int(np.floor((q - t0) / period + .25)) - k0 for _, q in quarters[1:]], k1 - k0]
    drawn = F / (depth / 2) * 130 if pulsating else F  # colours reach over the whole swing
    for q, (name, _) in enumerate(quarters):
        work.chapter(f"Messabschnitt Q{name}", first[q], first[q + 1])
    for k in range(k0, k1):
        i = k - k0
        if i in first[:-1] or (i - max(f for f in first if f <= i)) % 10 == 0:
            work.paragraph(i)
        enough = ((cyc >= k) & (cyc <= k + 1)).sum()
        work.word(i, i + 1, pulse_word(cyc, F, drawn, k, depth) if pulsating else kepler_word(cyc, F, k, depth), f"{unit} {i + 1}", "" if enough > (15 if pulsating else 100 * period / 2.2 * .8) else f"nur {enough} Messwerte")
    work.spiral("periode", f"Eine Windung je {unit}", "period", period_spiral(cyc, drawn, k0, k1), turns=k1 - k0, inner=.14, outer=.98)
    work.spiral("zeit", "Gleiche Zeit, gleiche Länge", "equal", spiral_of(kepler_strip(cyc, drawn, k0, k1)))
    return work.done()


# --------------------------------------------------------------------- CERN
GRAY = rgb("#cfc7ba")
PAIRS = {
    "cern": ("cern/roh/Dimuon_DoubleMu.csv", "CERN: hunderttausend Myonenpaare", "Myonenpaare", "Datensatz 545", "Myonen", 14, (3.0, 5.75),
             [(0, ""), (.70, "ρ/ω"), (.86, ""), (.98, "φ"), (1.06, ""), (2.9, "J/ψ"), (3.3, ""), (3.6, "ψ′"), (3.78, ""), (9.15, "Υ(1S)"), (9.75, "Υ(2S)"), (10.18, "Υ(3S)"), (10.55, ""), (80, "Z"), (100, "")],
             {0: "Leichte Mesonen", 2.9: "Charm: J/ψ und ψ′", 9.15: "Bottom: die Υ-Familie", 10.55: "Kontinuum", 80: "Z-Boson"}),
    "dielektron": ("dielektron/roh/dielectron.csv", "CERN: hunderttausend Elektronenpaare", "Elektronenpaare", "Datensatz 304", "Elektronen", 14, (3.0, 5.75),
                   [(0, ""), (2.9, "J/ψ"), (3.3, ""), (9.0, "Υ"), (10.6, ""), (80, "Z"), (100, "")], {0: "Unter dem J/ψ", 2.9: "Charm: J/ψ", 3.3: "Kontinuum", 9.0: "Bottom: Υ", 10.6: "Darüber", 80: "Z-Boson"}),
    "upsilon": ("upsilon/roh/Ymumu.csv", "CERN: die Υ-Familie aus der Nähe", "Υ-Familie", "Datensatz 545", "Myonen", 5, (3.4, 5.9),
                [(0, ""), (9.15, "Υ(1S)"), (9.75, "Υ(2S)"), (10.18, "Υ(3S)"), (10.55, "")], {0: "Darunter", 9.15: "Υ(1S), Υ(2S), Υ(3S)", 10.55: "Darüber"}),
}


def pairs_of(path: Path):
    """M, px1, py1, px2, py2, phi1, phi2, eta1, eta2, Run, Event per event."""
    rows = []
    with open(path) as fh:
        for r in csv.DictReader(fh):
            r = {k.strip(): v for k, v in r.items() if k}
            try:
                v = {k: float(r[k]) for k in ("E1", "E2", "pz1", "pz2", "px1", "py1", "px2", "py2", "phi1", "phi2", "eta1", "eta2", "Run", "Event")}
                m = float(r["M"]) if r.get("M") else math.sqrt(max(0, (v["E1"] + v["E2"]) ** 2 - sum((v[f"{a}1"] + v[f"{a}2"]) ** 2 for a in ("px", "py", "pz"))))
            except ValueError:
                continue
            rows.append([m, *(v[k] for k in ("px1", "py1", "px2", "py2", "phi1", "phi2", "eta1", "eta2", "Run", "Event"))])
    D = np.array(rows)
    D = D[np.isfinite(D).all(1)]
    return D[np.argsort(D[:, 0], kind="stable")]


def cern(ident: str, data: Path, out: Path):
    file, title, label, source, particle, per_px, logs, edges, titles = PAIRS[ident]
    D = pairs_of(data / file)
    M, n = D[:, 0], len(D)
    low, high = (f"{v:.1f}".replace(".", ",") for v in (M[0], M[-1]))
    work = Work(out, ident, title=title, short=label, group="cern", icon="hub", unit="Ereignis", height=118, length=n,
                subtitle=f"CMS Open Data, {source} (CC0). {n} Ereignisse mit zwei {particle}, {low}–{high} GeV, geordnet nach Masse.")
    work.m["legend"] = [["Wort", "Massenbereich: eine Resonanz (benanntes Teilchen) oder das Kontinuum dazwischen; Grenzen nach den bekannten Massen. Breite = Zahl der Ereignisse."],
                        ["Schlüsselbild", "Wie viele Ereignisse je Massenintervall (logarithmisch). In jedem Wort ist die Massenachse gedehnt."],
                        ["Kleine Bilder", f"Je 30 Ereignisse quer zum Strahl: die Flugbahnen der beiden {particle}."],
                        ["Streifen", f"Winkel zwischen den {particle}: unten 0°, oben 180°."],
                        ["Ordnung", "Ereignisse haben keine natürliche Reihenfolge. In der Reihenfolge der Aufnahme sieht jede Stelle etwa gleich aus."]]
    work.m["key"] = [[hexa(ORANGE), "Resonanz (Teilchen)"], ["#cfc7ba", "Kontinuum"]]
    spans, begun = [], []
    for (lo, name), nxt in zip(edges, [*edges[1:], (M[-1] + 1, "")]):
        a, b = np.searchsorted(M, [lo, nxt[0]])
        if b - a < 2:
            continue
        if lo in titles:
            begun.append((a, titles[lo]))
            work.paragraph(a)
        work.word(a, b, cern_word(D, a, b, name, per_px, logs), name or "Kontinuum", f"{M[a]:.2f}–{M[b - 1]:.2f} GeV, {b - a} Ereignisse".replace(".", ","))
        spans.append((a, b, name))
    for (a, name), nxt in zip(begun, [*begun[1:], (n, "")]):
        work.chapter(name, a, nxt[0])
    inside = np.zeros(n)
    band = np.empty((20, 9000, 3))
    for a, b, name in spans:
        inside[a:b] = bool(name)
        band[:, int(a / n * 9000):int(b / n * 9000)] = ORANGE if name else GRAY
    work.spiral("masse", "Geordnet nach Masse", "equal", spiral_of(np.concatenate([band, cern_strip(D, 0, n, 9000)])))
    O = np.lexsort((D[:, 10], D[:, 9]))
    col = np.array([inside[O][i * n // 9000:max(i * n // 9000 + 1, (i + 1) * n // 9000)].mean() for i in range(9000)])[:, None]
    band = (GRAY * (1 - col) + ORANGE * col)[None].repeat(20, 0)
    work.spiral("aufnahme", "In Reihenfolge der Aufnahme", "plain", spiral_of(np.concatenate([band, cern_strip(D[O], 0, n, 9000)])))
    return work.done()


# ---------------------------------------------------- Higgs to four leptons
def higgs(ident: str, data: Path, out: Path):
    events = []
    for p in sorted((data / "higgs/roh").glob("*.csv")):
        for r in csv.DictReader(open(p)):
            r = {k.strip(): v for k, v in r.items() if k}
            events.append((float(r["M"]), p.stem.split("_")[0], float(r["mZ1"]), float(r["mZ2"]), [(int(r[f"PID{i}"]), *(float(r[f"{k}{i}"]) for k in ("px", "py", "E"))) for i in (1, 2, 3, 4)]))
    events.sort(key=lambda e: e[0])
    n = len(events)
    M = np.array([e[0] for e in events])
    work = Work(out, ident, title="CERN: die Suche nach dem Higgs-Teilchen", short="Higgs", group="cern", icon="hub", unit="Ereignis", height=110, length=n,
                subtitle=f"CMS Open Data, Datensatz 5200 (CC0). {n} Ereignisse von 2011 und 2012 mit vier Leptonen, geordnet nach ihrer gemeinsamen Masse.")
    work.m["legend"] = [["Wort", "Bis zu sechs Ereignisse. Trennstelle: zwischen zwei Ereignissen."],
                        ["Kapitel", "Massenbereich. Zwischen 120 und 130 GeV liegt das Higgs-Teilchen; dort sind es mehr, als man ohne es erwartet. Welches einzelne Ereignis eines ist, weiß man nicht."],
                        ["Schlüsselbild", "Quer zum Strahl: vier Leptonen, je länger, desto mehr Impuls. Blau Myon, orange Elektron."],
                        ["Kleine Bilder", "Die Massen der beiden Paare, jede als Balken bis 100 GeV; die Linie ist die Masse des Z."],
                        ["Streifen", "Die Energien der vier Leptonen."]]
    work.m["key"] = [[hexa(BLUE), "Myon"], [hexa(ORANGE), "Elektron"], [hexa(WINE), "120 bis 130 GeV"]]
    parts = [(0, "Bis 80 GeV"), (80, "Z-Boson: 80 bis 100 GeV"), (100, "100 bis 120 GeV"), (120, "Higgs: 120 bis 130 GeV"), (130, "130 bis 180 GeV"), (180, "Zwei Z-Bosonen: über 180 GeV")]
    begun = []
    for (lo, name), nxt in zip(parts, [*parts[1:], (1e9, "")]):
        a, b = np.searchsorted(M, [lo, nxt[0]])
        if b == a:
            continue
        begun.append((a, name))
        work.paragraph(a)
        for s in range(a, b, 6):
            e = min(b, s + 6)
            work.word(s, e, higgs_word(events[s:e]), f"{M[s]:.0f}–{M[e - 1]:.0f} GeV" if e - s > 1 else f"{M[s]:.0f} GeV", f"{e - s} {'Ereignis' if e - s == 1 else 'Ereignisse'}")
    for (a, name), nxt in zip(begun, [*begun[1:], (n, "")]):
        work.chapter(name, a, nxt[0])
    W = 9000
    strip = np.empty((56, W, 3))
    strip[:] = TRACK
    for i, (m, flavour, *_rest) in enumerate(events):
        x0, x1 = int(i / n * W), int((i + 1) / n * W) - 4
        strip[:16, x0:x1] = WINE if 120 <= m < 130 else GRAY
        for j, (pid, _, _, energy) in enumerate(sorted(events[i][4], key=lambda v: -v[3])):
            h = int(np.clip(math.log1p(energy) / math.log1p(400), .05, 1) * 40)
            strip[56 - h:56, x0 + (x1 - x0) * j // 4:x0 + (x1 - x0) * (j + 1) // 4] = BLUE if abs(pid) == 13 else ORANGE
    work.spiral("masse", "Geordnet nach Masse", "equal", spiral_of(strip))
    return work.done()


ALL = {**{i: (lambda data, out, i=i: music.piece(i, data, out, Work)) for i in music.ALL},
       **{i: (lambda data, out, i=i: genomes.genome(i, data, out, Work, hexa)) for i in genomes.GENOMES},
       **{i: (lambda data, out, i=i, make=make: make(i, data, out)) for make, some in ((ekg, ECG), (gw, WAVES), (stars, STARS), (cern, PAIRS), (higgs, ["higgs"])) for i in some}}


def icons(out_dir: Path):
    """Icon and kind of works computed earlier, without computing them."""
    for path in out_dir.glob("*/manifest.json"):
        work = Work.__new__(Work)
        work.dir, work.written, work.m = path.parent, set(), json.loads(path.read_text())
        work.icon()
        work.m["kind"] = KIND[work.m["group"]]
        path.write_text(json.dumps(work.m, ensure_ascii=False))


def index(out_dir: Path):
    """What there is, for the projects' pages."""
    found = []
    for i in ALL:
        path = out_dir / ("musik" if i == "eroica" else i) / "manifest.json"
        if path.exists():
            m = json.loads(path.read_text())
            found.append({**{k: m.get(k) for k in ("id", "kind", "short", "icon", "title", "subtitle", "unit", "length", "version")}, "chapters": len(m["chapters"]), "words": len(m["words"])})
    (out_dir / "index.json").write_text(json.dumps(found, ensure_ascii=False))


if __name__ == "__main__":
    data_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    for which in sys.argv[3:] or ALL:
        if which == "icons":
            icons(out_dir)
        else:
            ALL[which](data_dir, out_dir)
    index(out_dir)
