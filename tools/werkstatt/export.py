"""Whole sequences of other data than film, as the app's workshop page
(/werkstatt) reads them: one folder per sequence with word pictures, the
spiral and a manifest.json.

    python -I export.py DATA_DIR OUT_DIR [musik bergkoenig ... genom ekg gw kepler cern]

DATA_DIR is data/sequenzen: one folder per sequence (roh, noten, texte,
abgeleitet). OUT_DIR is data/beispiele/werkstatt (what the dev
server serves as /werkstatt-daten).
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
import music  # noqa: E402
from pictures import *  # noqa: E402,F403


def hexa(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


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

    def done(self):
        for p in self.dir.iterdir():  # of an earlier run
            if p.name not in self.written and p.suffix in (".webp",):
                p.unlink()
        (self.dir / "manifest.json").write_text(json.dumps(self.m, ensure_ascii=False))
        size = sum(p.stat().st_size for p in self.dir.iterdir()) / 1e6
        print(f"{self.m['id']}: {len(self.m['words'])} Wörter, {len(self.m['paragraphs'])} Absätze, {len(self.m['chapters'])} Kapitel, {size:.0f} MB", flush=True)
        return self.m


# ------------------------------------------------------------------- genome
KIND_COLOR = [rgb("#35302c"), rgb("#8f8579"), rgb("#eda100"), rgb("#cfc5b6")]
KIND_NAME = {"CDS": "Protein-Gen", "rRNA": "rRNA", "tRNA": "tRNA", "D-loop": "Kontrollregion"}


def genom(data: Path, out: Path):
    gb = (data / "genom/roh/mensch-mitochondrium-NC_012920.gb").read_text()
    head, origin = gb.split("ORIGIN", 1)
    seq = re.sub(r"[^acgtn]", "", origin).upper()
    N = len(seq)
    feats = []
    for part in re.split(r"\n     (?=\S)", head.split("FEATURES", 1)[1]):
        m = re.match(r"(tRNA|rRNA|CDS|D-loop)\s+(\S+)", part)
        if not m:
            continue
        a = [int(x) for x in re.findall(r"\d+", m[2])]
        g, product = (re.search(rf'/{k}="([^"]+)"', part) for k in ("gene", "product"))
        for s, e in [(1, a[3]), (a[0], a[1])] if m[1] == "D-loop" else [(a[0], a[-1])]:
            feats.append((s - 1, e, m[1], "complement" in m[2], g[1] if g else "", re.sub(r"\s+", " ", product[1]) if product else ""))
    feats.sort()
    cut, end = [], 0
    for s, e, *rest in feats:
        s = max(s, end)
        if e > s:
            cut.append((s, e, *rest))
            end = e
    order = list(KIND_NAME)
    work = Work(out, "genom", title="Mitochondrien-DNA des Menschen", short="Genom", icon="biotech", unit="Base", height=118, length=N,
                subtitle=f"Vollständig, {N} Basen (NCBI NC_012920.1). Die tRNAs stehen wie Satzzeichen zwischen den Genen.")
    work.m["legend"] = [["Wort", "Ein Gen. Trennstelle: alle 90 Basen = 30 Codons, nie mitten im Codon."],
                        ["Schlüsselbild", "Protein-Gene: oben wasserabweisend (dunkel), unten wasserliebend (hell). Ein hoher dunkler Hügel ist meist ein Stück, das durch die Membran geht. Großer Buchstabe: die Aminosäure, die diese tRNA bringt. RNA und Kontrollregion: G gegen C aufsummiert."],
                        ["Kleine Bilder", "„Chaos-Game“-Punktbild der Basenfolge je Spalte."],
                        ["Streifen", "Eine Pixelspalte je Base, darunter der GC-Anteil."],
                        ["Pfeil ←", "Vom Gegenstrang gelesen."]]
    work.m["key"] = [[hexa(c), n] for c, n in zip(KIND_COLOR, KIND_NAME.values())] + [[hexa(c), f"Base {b}"] for b, c in BASES.items()]
    parts = {"": "Kontrollregion", "RNR1": "Ribosomale RNA", "ND1": "Komplex I: ND1, ND2", "COX1": "Komplex IV und V: COX und ATP", "ND3": "Komplex I: ND3 bis ND6", "CYTB": "Komplex III: CYTB"}
    kinds, starts, begun = np.zeros(N, int), [], []
    for i, (s, e, kind, rev, gene, product) in enumerate(cut):
        s = 0 if i == 0 else s
        e = cut[i + 1][0] if i + 1 < len(cut) else N
        kinds[s:e] = order.index(kind)
        starts.append((s, kind))
        title = "Kontrollregion (Ende)" if kind == "D-loop" and i else "Kontrollregion" if kind == "D-loop" else parts.get(gene)
        if title:
            begun.append((s, title))
            work.paragraph(s)
        cds = next(f for f in feats if f[4] == gene and f[2] == kind) if kind == "CDS" else None
        label = "Kontrollregion" if kind == "D-loop" else gene
        work.word(s, e, genome_word(seq, s, e, kind, rev, gene, product, KIND_COLOR[order.index(kind)], cds), label, f"{KIND_NAME[kind]}{', ' + product if product else ''}{', Gegenstrang' if rev and kind != 'D-loop' else ''}")
    for (s, title), nxt in zip(begun, [*begun[1:], (N, "")]):
        work.chapter(title, s, nxt[0])
    strip = np.empty((56, N, 3))
    strip[:22] = np.array(KIND_COLOR)[kinds][None]
    strip[22:] = np.array([BASES.get(b, MUTED) for b in seq])[None]
    work.spiral("folge", "Ganzes Molekül", "equal", spiral_of(fit(strip, 10000, 56)))
    return work.done()


# ---------------------------------------------------------------------- ECG
def ekg(data: Path, out: Path):
    from scipy.ndimage import median_filter
    fs, px = 360, 150
    sig, ann = read_mitdb(data / "ekg/roh/mitdb-119")
    total = sig.shape[1]
    sig = np.stack([s - median_filter(s[::6], 121).repeat(6)[:len(s)] for s in np.pad(sig, ((0, 0), (0, 6 - total % 6)), mode="edge")])
    beats = [(t, c) for t, c, _ in ann if c in (1, 5)]
    rhythm = [(t, aux) for t, c, aux in ann if aux.startswith("(")]
    times = np.array([t for t, _ in beats])
    names = {"(N": "Normal", "(B": "Bigeminus", "(T": "Trigeminus"}
    n_pvc = sum(c == 5 for _, c in beats)
    work = Work(out, "ekg", title="EKG: ein Herz, 30 Minuten", short="EKG", icon="monitor_heart", unit="s", height=110, length=total / fs,
                subtitle=f"MIT-BIH Arrhythmia Database, Aufzeichnung 119 (PhysioNet). {len(beats) - n_pvc} normale Schläge, {n_pvc} Extraschläge, von Ärzten annotiert.")
    work.m["legend"] = [["Wort", "Schläge bis zum nächsten Extraschlag, höchstens fünf. Trennstelle: zwischen zwei Schlägen."],
                        ["Absatz", "Der ärztlich annotierte Rhythmus. Bigeminus: jeder zweite Schlag ist ein Extraschlag, Trigeminus: jeder dritte."],
                        ["Kapitel", "Fünf Minuten."],
                        ["Schlüsselbild", "Die Herzstromkurve, Ableitung MLII kräftig, V1 dünn."],
                        ["Kleine Bilder", "Phasenbild je Schlag: Spannung gegen Spannung 40 ms später."],
                        ["Streifen", "Beide Ableitungen als Farbe: orange positiv, blau negativ."]]
    work.m["key"] = [[hexa(BLUE), "normaler Schlag"], [hexa(ORANGE), "Extraschlag (PVC)"]]

    def edge(i):
        if i <= 0:
            return 0
        return total if i >= len(beats) else int(times[i] - .36 * (times[i] - times[i - 1]))

    marks = {}
    for t, r in rhythm:
        marks.setdefault(int(np.searchsorted(times, t - 40)), names.get(r, r.strip("(")))
    chapter_at = {int(np.searchsorted(times, m * 300 * fs)) for m in range(6)}
    group, current = [], ""
    work.paragraph(0, marks.get(0, ""))

    def flush():
        if group:
            s, e = edge(group[0]), edge(group[-1] + 1)
            word = ecg_word(sig, beats, group, edge, fs, px)
            work.word(s / fs, e / fs, word, f"{len(group)} {'Schlag' if len(group) == 1 else 'Schläge'}", "mit Extraschlag am Ende" if beats[group[-1]][1] == 5 else "")
            group.clear()

    for i in range(len(beats)):
        if i and (i in marks or i in chapter_at):
            flush()
            current = marks.get(i, current)
            work.paragraph(edge(i) / fs, current)
        current = marks.get(i, current)
        group.append(i)
        if beats[i][1] == 5 or len(group) == 5:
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
        strip[Hs - h:, x0:x1] = ORANGE if c == 5 else BLUE
    work.spiral("zeit", "30 Minuten, ein Strich je Schlag", "equal", spiral_of(strip))
    return work.done()


# ------------------------------------------------------- gravitational wave
def gw(data: Path, out: Path):
    from scipy.io import wavfile
    from scipy.signal import resample, welch
    with gzip.open(data / "gravitationswelle/roh/GW150914-H1.txt.gz", "rt") as fh:
        x = np.array([float(ln) for ln in fh if ln.strip() and not ln.startswith("#")])
    fs, n = 4096, len(x)
    win, ramp = np.ones(n), np.hanning(fs)
    win[:fs // 2], win[-fs // 2:] = ramp[:fs // 2], ramp[-fs // 2:]
    X, f = np.fft.rfft((x - x.mean()) * win), np.fft.rfftfreq(n, 1 / fs)
    pf, psd = welch(x, fs, nperseg=4 * fs, average="median")
    Xw = X / np.sqrt(np.interp(f, pf, psd) * fs / 2)
    white = np.fft.irfft(Xw * ((f > 35) & (f < 350)), n)
    white /= np.std(white[2 * fs:-2 * fs])
    freqs = np.geomspace(28, 420, 72)
    E = np.empty((72, n // 8))
    for i, f0 in enumerate(freqs):
        full = np.zeros(n, complex)
        full[:len(Xw)] = Xw * np.exp(-((f - f0) / (f0 / 7)) ** 2)
        e = (np.abs(np.fft.ifft(full)) ** 2)[::8]
        E[i] = e / np.median(e[fs // 4:-fs // 4])
    inner = (np.arange(n) > 12 * fs) & (np.arange(n) < 19 * fs)
    peak = np.argmax(np.where(inner, np.abs(white), 0)) / fs
    trim, length = 2, n / fs - 4  # the whitening rings at both ends
    work = Work(out, "gravitationswelle", title="Gravitationswelle GW150914", short="Gravitationswelle", icon="waves", unit="s", height=118, length=length,
                subtitle="LIGO Hanford, 32 Sekunden mit 4096 Messungen je Sekunde (GWOSC, CC BY 4.0); gezeigt 28 s ohne die Ränder. 14. September 2015.")
    work.m["legend"] = [["Wort", "Eine Sekunde Rauschen, oder das Ereignis. Dessen Grenzen liegen hier fest um die lauteste Stelle."],
                        ["Dehnung", "Das Ereignis dauert 0,25 s und ist 12,5-fach gedehnt. Wort anklicken und den Regler „Dehnung dieses Worts“ auf 0,08 ziehen: So groß ist es im Maßstab der anderen."],
                        ["Schlüsselbild", "Energie über Zeit und Tonhöhe (28–420 Hz) als Schatten, darüber die Schwingung, vom Rauschgrund bereinigt."],
                        ["Kleine Bilder", "Phasenbild: Schwingung gegen Schwingung 3 ms später. Rauschen bleibt ein Knäuel, das Signal öffnet sich."],
                        ["Streifen", "Energie je Frequenz."],
                        ["Ton", "Die bereinigte Schwingung selbst, hörbar gemacht. Kopfhörer: es ist tief."]]
    ev0, ev1 = peak - .20, peak + .045
    edges = [t for t in range(trim, trim + int(length) + 1) if t <= ev0 - .4 or t >= ev1 + .4]
    edges = sorted([*edges, ev0, ev1])
    marks = {trim: "Rauschen", ev0: "Ereignis", ev1: "Rauschen"}
    for a, b in zip(edges[:-1], edges[1:]):
        if a in marks:
            work.paragraph(a - trim, marks[a])
        if a == ev0:
            # 12.5 times as wide as the rest
            work.word(a - trim, b - trim, gw_word(white, E, fs, a, b, 8750), "Ereignis", "zwei Schwarze Löcher verschmelzen; 12,5-fach gedehnt")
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
def kepler(data: Path, out: Path):
    from astropy.io import fits
    period, t0 = 2.204735, 2454954.357462 - 2454833
    T, F, quarters = [], [], []
    for p in sorted((data / "exoplanet/roh").glob("*_llc.fits")):
        with fits.open(p) as h:
            t, fl = np.array(h[1].data["TIME"], float), np.array(h[1].data["PDCSAP_FLUX"], float)
        ok = np.isfinite(t) & np.isfinite(fl)
        t, fl = t[ok], fl[ok]
        calm = np.abs(((t - t0) / period + .25) % 1 - .25) > .05
        trend = np.array([np.median(fl[calm & (np.abs(t - x) < period * 1.5)]) for x in t])
        T.append(t)
        F.append((fl / trend - 1) * 1e6)
        quarters.append(t[0])
    T, F = np.concatenate(T), np.concatenate(F)
    cyc = (T - t0) / period + .25
    k0, k1 = int(np.floor(cyc.min())), int(np.ceil(cyc.max()))
    depth = -np.median(F[np.abs(cyc % 1 - .25) < .015])
    work = Work(out, "exoplanet", title="Ein Planet umkreist seinen Stern", short="Exoplanet", icon="public", unit="Umlauf", height=110, length=k1 - k0,
                subtitle=f"Kepler-Lichtkurve von HAT-P-7 (MAST, CC0), ein Messwert je 30 min. Ein Umlauf dauert 2,2047 Tage. Der Planet verdeckt {f'{depth / 1e4:.2f}'.replace('.', ',')} % des Lichts.")
    work.m["legend"] = [["Wort", "Ein Umlauf des Planeten."], ["Kapitel", "Messabschnitt des Teleskops (Q0 bis Q2)."],
                        ["Schlüsselbild", "Helligkeit; der tiefe Einbruch ist der Vorübergang vor dem Stern."],
                        ["Kleine Bilder", "Dieselbe Kurve, 15-fach vergrößert: das Licht des Planeten selbst, mit Phasen wie der Mond. Bei 3/4 des Wortes verschwindet er hinter dem Stern."],
                        ["Streifen", "Helligkeit als Farbe, vergrößert."],
                        ["Spirale", "Mit einer Windung je Umlauf fällt Gleiches auf Gleiches."]]
    work.m["key"] = [[hexa(ORANGE), "heller als im Mittel"], [hexa(BLUE), "dunkler"], [hexa(INK), "Vorübergang"], [hexa(GRID), "keine Messung"]]
    first = [0, *[int(np.floor((q - t0) / period + .25)) - k0 for q in quarters[1:]], k1 - k0]
    for q in range(len(quarters)):
        work.chapter(f"Messabschnitt Q{q}", first[q], first[q + 1])
    for k in range(k0, k1):
        i = k - k0
        if i in first[:-1] or (i - max(f for f in first if f <= i)) % 10 == 0:
            work.paragraph(i)
        enough = ((cyc >= k) & (cyc <= k + 1)).sum()
        work.word(i, i + 1, kepler_word(cyc, F, k, depth), f"Umlauf {i + 1}", "" if enough > 100 else f"nur {enough} Messwerte")
    work.spiral("periode", "Eine Windung je Umlauf", "period", period_spiral(cyc, F, k0, k1), turns=k1 - k0, inner=.14, outer=.98)
    work.spiral("zeit", "Gleiche Zeit, gleiche Länge", "equal", spiral_of(kepler_strip(cyc, F, k0, k1)))
    return work.done()


# --------------------------------------------------------------------- CERN
def cern(data: Path, out: Path):
    rows = []
    with open(data / "cern/roh/Dimuon_DoubleMu.csv") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append([float(r[k]) for k in ("M", "px1", "py1", "px2", "py2", "phi1", "phi2", "eta1", "eta2", "Run", "Event")])
            except ValueError:
                continue
    D = np.array(rows)
    D = D[np.isfinite(D).all(1)]
    D = D[np.argsort(D[:, 0], kind="stable")]
    M, n = D[:, 0], len(D)
    work = Work(out, "cern", title="CERN: hunderttausend Myonenpaare", short="CERN", icon="hub", unit="Ereignis", height=118, length=n,
                subtitle=f"CMS Open Data, Datensatz 545 (CC0). {n} Ereignisse mit zwei Myonen, 0,3–299 GeV, geordnet nach Masse.")
    work.m["legend"] = [["Wort", "Massenbereich: eine Resonanz (benanntes Teilchen) oder das Kontinuum dazwischen; Grenzen nach den bekannten Massen. Breite = Zahl der Ereignisse."],
                        ["Schlüsselbild", "Wie viele Ereignisse je Massenintervall (logarithmisch). In jedem Wort ist die Massenachse gedehnt."],
                        ["Kleine Bilder", "Je 30 Ereignisse quer zum Strahl: die Flugbahnen der beiden Myonen."],
                        ["Streifen", "Winkel zwischen den Myonen: unten 0°, oben 180°."],
                        ["Ordnung", "Ereignisse haben keine natürliche Reihenfolge. In der Reihenfolge der Aufnahme sieht jede Stelle etwa gleich aus."]]
    work.m["key"] = [[hexa(ORANGE), "Resonanz (Teilchen)"], ["#cfc7ba", "Kontinuum"]]
    edges = [(M[0], ""), (.70, "ρ/ω"), (.86, ""), (.98, "φ"), (1.06, ""), (2.9, "J/ψ"), (3.3, ""), (3.6, "ψ′"), (3.78, ""), (9.15, "Υ(1S)"), (9.75, "Υ(2S)"), (10.18, "Υ(3S)"), (10.55, ""), (80, "Z"), (100, "")]
    titles = {M[0]: "Leichte Mesonen", 2.9: "Charm: J/ψ und ψ′", 9.15: "Bottom: die Υ-Familie", 10.55: "Kontinuum", 80: "Z-Boson"}
    spans, begun = [], []
    for (lo, name), nxt in zip(edges, [*edges[1:], (M[-1] + 1, "")]):
        a, b = np.searchsorted(M, [lo, nxt[0]])
        if lo in titles:
            begun.append((a, titles[lo]))
            work.paragraph(a)
        work.word(a, b, cern_word(D, a, b, name, 14), name or "Kontinuum", f"{M[a]:.2f}–{M[b - 1]:.2f} GeV, {b - a} Ereignisse".replace(".", ","))
        spans.append((a, b, name))
    for (a, title), nxt in zip(begun, [*begun[1:], (n, "")]):
        work.chapter(title, a, nxt[0])
    inside = np.zeros(n)
    band = np.empty((20, 9000, 3))
    for a, b, name in spans:
        inside[a:b] = bool(name)
        band[:, int(a / n * 9000):int(b / n * 9000)] = ORANGE if name else rgb("#cfc7ba")
    work.spiral("masse", "Geordnet nach Masse", "equal", spiral_of(np.concatenate([band, cern_strip(D, 0, n, 9000)])))
    O = np.lexsort((D[:, 10], D[:, 9]))
    col = np.array([inside[O][i * n // 9000:(i + 1) * n // 9000].mean() for i in range(9000)])[:, None]
    band = (rgb("#cfc7ba") * (1 - col) + ORANGE * col)[None].repeat(20, 0)
    work.spiral("aufnahme", "In Reihenfolge der Aufnahme", "plain", spiral_of(np.concatenate([band, cern_strip(D[O], 0, n, 9000)])))
    return work.done()


ALL = {**{i: (lambda data, out, i=i: music.piece(i, data, out, Work)) for i in music.ALL}, "genom": genom, "ekg": ekg, "gw": gw, "kepler": kepler, "cern": cern}

if __name__ == "__main__":
    data_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    for which in sys.argv[3:] or ALL:
        ALL[which](data_dir, out_dir)
    order = [*music.ALL, "genom", "ekg", "gravitationswelle", "exoplanet", "cern"]
    index = []
    for i in order:
        path = out_dir / i / "manifest.json"
        if path.exists():
            m = json.loads(path.read_text())
            index.append({k: m[k] for k in ("id", "group", "short", "icon", "title")})
    (out_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False))
