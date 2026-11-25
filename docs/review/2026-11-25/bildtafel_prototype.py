"""Prototype image board ("Bildtafel"): OM images and spirals from other
sequence data than film. Not wired into the app -- it is there to look at
and to decide from.

    python -I bildtafel_prototype.py DATA_DIR OUT_DIR [musik genom ekg gw kepler cern]

DATA_DIR is data/beispiele (sources and licences: its README.md). Needs
numpy, scipy, opencv, pillow, astropy and -- for the music -- librosa.

One anatomy for all, the one of an OM image:

    key band      the picture one looks at (film: the key frames)
    glyph band    small pictures (film: the thumbnails)
    strip         everything, one column per moment (film: the slit scan)

A word is a piece with `breaks`, the places a line may divide it. The
spiral is the strip of the whole sequence, wound by the app's own renderer
(workers/video icon.py), unchanged; only the light curve is also wound
with one turn per period.
"""

from __future__ import annotations

import csv
import gzip
import importlib.util
import math
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("icon", REPO / "workers/video/src/seqcarto_video/icon.py")
icon = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(icon)


def rgb(hexa: str) -> np.ndarray:
    return np.array([int(hexa[i:i + 2], 16) for i in (1, 3, 5)], float)


PAPER, INK, MUTED = rgb("#fbf8f3"), rgb("#1c1917"), rgb("#78716c")
GRID = rgb("#e3ddd3")
TRACK = rgb("#f0eae0")  # under a sparse strip, so the spaces in it show
# checked with the palette validator: told apart by everyone, every pair
BLUE, ORANGE, AQUA, WINE = rgb("#2a78d6"), rgb("#eb6834"), rgb("#1baf7a"), rgb("#a8326e")
KEY, GLYPH, STRIP = 150, 60, 46
HEIGHT = KEY + GLYPH + STRIP
SS = 2


# ------------------------------------------------------------------ drawing
def heat(v, color=INK, paper=PAPER):
    v = np.clip(np.nan_to_num(v), 0, 1)[..., None]
    return paper * (1 - v) + color * v


def diverging(v):
    """-1 blue .. 0 paper .. 1 orange"""
    v = np.nan_to_num(v)
    return np.where((v >= 0)[..., None], heat(v, ORANGE), heat(-v, BLUE))


def fit(img, w, h):
    """Averaged where it shrinks, as a slit scan is scaled down."""
    img = np.asarray(img, np.float32)
    for target, axis in ((h, 0), (w, 1)):
        size = img.shape[axis]
        shape = (img.shape[1], target) if axis == 0 else (target, img.shape[0])
        img = cv2.resize(img, shape, interpolation=cv2.INTER_AREA if target < size else cv2.INTER_NEAREST)
    return img


class Canvas:
    def __init__(self, w, h=HEIGHT):
        self.w, self.h = max(2, int(round(w))), h
        self.a = np.empty((h * SS, self.w * SS, 3), np.uint8)
        self.a[:] = PAPER.astype(np.uint8)

    def _p(self, pts):
        return np.round(np.asarray(pts, float) * SS * 16).astype(np.int32)

    def line(self, pts, color=INK, width=1.0):
        pts = np.asarray(pts, float)
        if len(pts) > 1:
            cv2.polylines(self.a, [self._p(pts)], False, tuple(map(int, color)), max(1, round(width * SS)), cv2.LINE_AA, 4)

    def poly(self, pts, color):
        cv2.fillPoly(self.a, [self._p(pts)], tuple(map(int, color)), cv2.LINE_AA, 4)

    def dot(self, x, y, r, color=INK):
        cv2.circle(self.a, tuple(self._p([x, y])), int(r * SS * 16), tuple(map(int, color)), -1, cv2.LINE_AA, 4)

    def ring(self, x, y, r, color=GRID, width=1):
        cv2.circle(self.a, tuple(self._p([x, y])), int(r * SS * 16), tuple(map(int, color)), max(1, round(width * SS)), cv2.LINE_AA, 4)

    def image(self, img, x, y, w, h):
        x0, x1 = round(x * SS), min(self.a.shape[1], round((x + w) * SS))
        y0, y1 = round(y * SS), round((y + h) * SS)
        if x1 > x0:
            self.a[y0:y1, x0:x1] = np.clip(fit(img, x1 - x0, y1 - y0), 0, 255).astype(np.uint8)

    def out(self):
        return cv2.resize(self.a, (self.w, self.h), interpolation=cv2.INTER_AREA)


_FONTS = Path(__import__("matplotlib").get_data_path()) / "fonts/ttf"


def font(size, bold=False):
    return ImageFont.truetype(str(_FONTS / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)


def text_on(img, x, y, text, size, color=INK, bold=False, anchor="la"):
    im = Image.fromarray(img)
    ImageDraw.Draw(im).text((x, y), text, font=font(size, bold), fill=tuple(map(int, color)), anchor=anchor)
    return np.array(im)


@dataclass
class Word:
    img: np.ndarray
    breaks: list  # x of every possible division, 0 and the width included


@dataclass
class Chapter:
    title: str
    words: list = field(default_factory=list)


@dataclass
class Board:
    name: str
    title: str
    subtitle: str
    legend: list           # (heading, text)
    chapters: list
    spirals: list          # (caption, RGBA)
    key: list = field(default_factory=list)  # (color, text)
    word_h: int = 132


def spiral_of(strip, gaps=()):
    """The app's own spiral, from a strip (H x W x 3, RGB); the gaps are
    what the editor lays over it as paper-coloured spaces (t, width)."""
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "strip.png"
        cv2.imwrite(str(p), np.clip(strip, 0, 255).astype(np.uint8)[..., ::-1])
        bgra = icon.render_spiral([p])
    pic = bgra[..., [2, 1, 0, 3]].copy()
    s = icon.PIXELS_PER_UNIT
    for t, width in gaps:
        x, y = icon.spiral_point(t)
        dx, dy = x - icon.SIZE / 2, y - icon.SIZE / 2
        r = math.hypot(dx, dy)
        reach = icon.BAND / 2 + 1
        a, b = [(int((icon.SIZE / 2 + dx * (r + k) / r) * s), int((icon.SIZE / 2 + dy * (r + k) / r) * s)) for k in (-reach, reach)]
        hole = np.zeros(pic.shape[:2], np.uint8)
        cv2.line(hole, a, b, 255, max(1, round(width * s)))
        pic[..., 3] = np.where(hole > 0, 0, pic[..., 3])
    return pic


# -------------------------------------------------------------------- pages
def flow(board: Board, width=1150):
    scale = board.word_h / HEIGHT
    gap, leading = 15, 24
    rows = []  # ("title", text) | ("line", [(PIL, divided_after)])
    for ch in board.chapters:
        rows.append(("title", ch.title))
        line, x = [], 0
        for word in ch.words:
            im = Image.fromarray(word.img)
            im = im.resize((max(1, round(im.width * scale)), board.word_h), Image.LANCZOS)
            cuts = [round(b * scale) for b in word.breaks]
            cuts[-1] = im.width
            x += gap if line else 0
            if line and cuts[-1] - cuts[0] + x > width and cuts[1] + x > width:
                rows.append(("line", line))
                line, x = [], 0
            start = 0
            while start < len(cuts) - 1:  # as many columns as still fit
                end = start + 1
                while end < len(cuts) - 1 and x + cuts[end + 1] - cuts[start] <= width - 10:
                    end += 1
                divided = end < len(cuts) - 1
                piece = im.crop((cuts[start], 0, cuts[end], board.word_h))
                line.append((x, piece, divided))
                x += piece.width
                if divided:
                    rows.append(("line", line))
                    line, x = [], 0
                start = end
        if line:
            rows.append(("line", line))
    h = sum(34 if k == "title" else board.word_h + leading for k, _ in rows)
    page = Image.new("RGB", (width, h), tuple(PAPER.astype(int)))
    draw = ImageDraw.Draw(page)
    y = 0
    for kind, row in rows:
        if kind == "title":
            draw.text((0, y + 6), row, font=font(15, True), fill=tuple(INK.astype(int)))
            y += 34
            continue
        for x, piece, divided in row:
            page.paste(piece, (x, y))
            if divided:
                ex = x + piece.width
                draw.line((ex + 2, y + board.word_h // 2, ex + 9, y + board.word_h // 2), fill=tuple(INK.astype(int)), width=2)
        y += board.word_h + leading
    return page


def wrap(draw, text, f, width):
    lines, cur = [], ""
    for w in text.split():
        if draw.textlength(f"{cur} {w}".strip(), font=f) > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + [cur]


def render(board: Board, out: Path):
    m, left, right = 44, 1150, 500
    page = flow(board, left)
    W = m * 3 + left + right
    probe = ImageDraw.Draw(Image.new("RGB", (4, 4)))
    side = []
    y = 0
    for cap, pic in board.spirals:
        side.append(("pic", y, pic))
        y += 500
        for ln in wrap(probe, cap, font(14), right):
            side.append(("small", y, ln))
            y += 20
        y += 18
    for color, label in board.key:
        side.append(("key", y, (color, label)))
        y += 24
    y += 10 if board.key else 0
    for head, body in board.legend:
        side.append(("head", y, head))
        y += 21
        for ln in wrap(probe, body, font(14), right):
            side.append(("body", y, ln))
            y += 20
        y += 9
    top = 112
    H = top + max(page.height, y) + m
    im = Image.new("RGB", (W, H), tuple(PAPER.astype(int)))
    d = ImageDraw.Draw(im)
    d.text((m, 30), board.title, font=font(30, True), fill=tuple(INK.astype(int)))
    d.text((m, 72), board.subtitle, font=font(15), fill=tuple(MUTED.astype(int)))
    im.paste(page, (m, top))
    x0 = m * 2 + left
    for kind, sy, what in side:
        py = top + sy
        if kind == "pic":
            p = Image.fromarray(what).resize((490, 490), Image.LANCZOS)
            im.paste(p, (x0, py), p if p.mode == "RGBA" else None)
        elif kind == "key":
            d.rounded_rectangle((x0, py + 3, x0 + 14, py + 17), 3, fill=tuple(what[0].astype(int)))
            d.text((x0 + 24, py), what[1], font=font(14), fill=tuple(INK.astype(int)))
        else:
            f, c = {"small": (font(14), MUTED), "head": (font(14, True), INK), "body": (font(14), INK)}[kind]
            d.text((x0, py), what, font=f, fill=tuple(c.astype(int)))
    im.save(out / f"{board.name}.png")
    print(board.name, im.size, "Wörter:", sum(len(c.words) for c in board.chapters), flush=True)


# -------------------------------------------------------------------- music
SR, HOP, BINS_OCT = 22050, 512, 36
FIFTHS = [(pc * 7) % 12 for pc in range(12)]  # pitch class -> place on the circle of fifths


def fifths_color(pos, strength=1.0):
    """Hue = place on the circle of fifths (cyclic, 0..12): keys that are
    close sound close and look close."""
    import colorsys
    return np.array(colorsys.hsv_to_rgb((pos % 12) / 12, 0.68 * strength, 0.78)) * 255


def musik(data: Path) -> Board:
    import librosa
    names = ["I. Allegro con brio", "II. Marcia funebre: Adagio assai", "III. Scherzo: Allegro vivace", "IV. Finale: Allegro molto"]
    files = sorted((data / "musik").glob("eroica-*.mp3"))
    fifth_hue = np.array([fifths_color(FIFTHS[pc]) for pc in range(12)])
    strips, lengths, chapters = [], [], []
    px = 62  # per second
    for movement, (f, name) in enumerate(zip(files, names)):
        y, _ = librosa.load(f, sr=SR, mono=True)
        fmin = librosa.note_to_hz("C2")
        # the whole movement, coarsely: its strip for the spiral
        C = np.abs(librosa.cqt(y, sr=SR, hop_length=2048, fmin=fmin, n_bins=12 * 6, bins_per_octave=12))
        n = C.shape[1] // 4
        C = C[:, :n * 4].reshape(72, n, 4).mean(-1)
        db = librosa.amplitude_to_db(C, ref=np.percentile(C, 99.9))
        pcs = np.arange(72) % 12
        # tonal centre per moment: the mean direction on the circle of fifths
        chroma = np.array([C[pcs == p].sum(0) for p in range(12)])
        kernel = np.hanning(21)
        chroma = np.array([np.convolve(c, kernel, "same") for c in chroma])
        z = (chroma * np.exp(2j * np.pi * np.array(FIFTHS) / 12)[:, None]).sum(0) / (chroma.sum(0) + 1e-9)
        pos = (np.angle(z) / (2 * np.pi) * 12) % 12
        tint = np.array([fifths_color(p) for p in pos])
        v = np.clip((db + 48) / 44, 0, 1) ** 0.7
        strip = TRACK * (1 - v[..., None]) + tint[None] * v[..., None]
        strips.append(strip[::-1])
        lengths.append(strip.shape[1])
        # the opening as words
        seconds = 34
        yy = y[:int((seconds + 8) * SR)]
        onset0 = int(np.argmax(librosa.feature.rms(y=yy, hop_length=HOP)[0] > 0.004)) * HOP
        yy = yy[max(0, onset0 - HOP * 4):]
        chapters.append(Chapter(f"{name}  (Beginn, {seconds} s von {len(y) / SR / 60:.0f} min)", music_words(yy, seconds, px, fifth_hue)))
        del y
    whole = np.concatenate(strips, 1)
    ends = np.cumsum(lengths) / sum(lengths)
    return Board(
        "1-musik", "Musik: Beethoven, Sinfonie Nr. 3 „Eroica“",
        "Aufnahme Musopen (gemeinfrei), archive.org. Vier Sätze = vier Kapitel. Links die Satzanfänge, rechts die ganze Sinfonie.",
        [("Wort", "Musikalischer Abschnitt, automatisch getrennt, wo sich Klang und Harmonie ändern (4–13 s)."),
         ("Schlüsselbild", "Alle klingenden Töne, hoch = oben. Schwarze Linie: die stärkste Stimme, automatisch geschätzt und nicht geprüft."),
         ("Kleine Bilder", "Harmonie-Rosette: welche der 12 Töne klingen, im Quintenzirkel angeordnet."),
         ("Streifen", "Spektrum je Moment. Das ist das Gegenstück zum Slit-Scan."),
         ("Farbe", "Ort im Quintenzirkel: verwandte Tonarten haben ähnliche Farben.")],
        chapters, [("Die ganze Sinfonie (48 min), von außen nach innen. Farbe = tonales Zentrum. Lücken = Sätze.", spiral_of(fit(whole, 9000, 72), [(t, 7) for t in ends[:-1]]))],
        word_h=118)


def music_words(y, seconds, px, fifth_hue):
    import librosa
    fmin = librosa.note_to_hz("C2")
    nb = BINS_OCT * 6
    C = np.abs(librosa.cqt(y, sr=SR, hop_length=HOP, fmin=fmin, n_bins=nb, bins_per_octave=BINS_OCT))
    db = librosa.amplitude_to_db(C, ref=np.max)
    fps = SR / HOP
    # against the loudest within 3 s, not of the whole: quiet passages stay readable
    from scipy.ndimage import maximum_filter1d, gaussian_filter1d
    near = gaussian_filter1d(maximum_filter1d(db.max(0), int(3 * fps)), fps)
    local = db - np.maximum(near, -38)
    chroma = librosa.feature.chroma_cqt(C=C, bins_per_octave=BINS_OCT, n_chroma=12)
    rms = librosa.feature.rms(y=y, hop_length=HOP)[0][:C.shape[1]]
    mfcc = librosa.feature.mfcc(y=y, sr=SR, hop_length=HOP, n_mfcc=8)[:, :C.shape[1]]
    feats = np.vstack([chroma * 2, librosa.util.normalize(mfcc, axis=1), np.log(rms + 1e-3)[None] / 2])
    # novelty: how different 2 s before and 2 s after are
    w = int(2 * fps)
    cum = np.cumsum(np.pad(feats, ((0, 0), (1, 0))), 1)
    T = feats.shape[1]
    nov = np.zeros(T)
    for i in range(w, T - w):
        nov[i] = np.linalg.norm((cum[:, i] - cum[:, i - w]) / w - (cum[:, i + w] - cum[:, i]) / w)
    beats = librosa.beat.beat_track(y=y, sr=SR, hop_length=HOP)[1]
    cuts, start, limit = [0], 0, int(seconds * fps)
    while limit - start > 13 * fps:
        lo, hi = start + int(4 * fps), min(start + int(13 * fps), limit - int(4 * fps))
        i = lo + int(np.argmax(nov[lo:hi]))
        if len(beats):
            b = int(beats[np.argmin(np.abs(beats - i))])
            i = b if lo <= b <= hi else i
        cuts.append(i)
        start = i
    cuts.append(limit)
    # the most salient upper voice: harmonic sum, then the smoothest path
    P = np.clip((db + 50) / 50, 0, 1)
    sal = np.zeros((nb, T))
    for k, wt in ((1, 1.0), (2, .6), (3, .4), (4, .25)):
        s = int(round(BINS_OCT * math.log2(k)))
        sal[:nb - s] += wt * P[s:]
    lo, hi = BINS_OCT, BINS_OCT * 5
    sal = sal[lo:hi] + np.linspace(0, .25, hi - lo)[:, None]
    n = hi - lo
    score, back = sal[:, 0].copy(), np.zeros((n, T), int)
    dist = np.abs(np.subtract.outer(np.arange(n), np.arange(n)))
    cost = 0.02 * np.minimum(dist, 24)
    for t in range(1, T):
        m = score[None] - cost
        back[:, t] = m.argmax(1)
        score = m.max(1) + sal[:, t]
    path = np.zeros(T, int)
    path[-1] = score.argmax()
    for t in range(T - 1, 0, -1):
        path[t - 1] = back[path[t], t]
    melody = path + lo
    voiced = rms > 0.15 * np.percentile(rms, 95)

    hue = fifth_hue[(np.round(np.arange(nb) / (BINS_OCT / 12)).astype(int)) % 12]
    words = []
    b0, b1 = 18, BINS_OCT * 5 + 12  # the visible range
    for s, e in zip(cuts[:-1], cuts[1:]):
        W = (e - s) / fps * px
        c = Canvas(W)
        v = np.clip((local[b0:b1, s:e] + 34) / 30, 0, 1) ** 1.2
        c.image((PAPER * (1 - v[..., None]) + hue[b0:b1, None] * v[..., None])[::-1], 0, 0, W, KEY)
        xs = np.arange(e - s) / fps * px
        ys = KEY - (melody[s:e] - b0 + .5) / (b1 - b0) * KEY
        run = []
        for i in range(e - s):
            jump = run and abs(melody[s + i] - melody[s + i - 1]) > 7
            if not voiced[s + i] or jump:
                if len(run) > 5:
                    c.line(run, INK, 2)
                run = []
            if voiced[s + i]:
                run.append((xs[i], ys[i]))
        if len(run) > 5:
            c.line(run, INK, 2)
        count = max(1, round(W / 58))
        for g in range(count):
            a, b = s + (e - s) * g // count, s + (e - s) * (g + 1) // count
            ch = chroma[:, a:b].mean(1)
            ch = ch / (ch.max() + 1e-9)
            cx, cy, R = (g + .5) * W / count, KEY + GLYPH / 2, 24
            c.ring(cx, cy, R)
            for pc in range(12):
                an = 2 * np.pi * FIFTHS[pc] / 12
                r = R * (.12 + .88 * ch[pc] ** 2)
                c.line([(cx, cy), (cx + r * math.sin(an), cy - r * math.cos(an))], fifth_hue[pc], 3)
        sp = np.clip((local[:, s:e] + 34) / 32, 0, 1)
        sp = sp[:nb // 4 * 4].reshape(nb // 4, 4, -1).max(1)
        h4 = hue[2::4]
        c.image((PAPER * (1 - sp[..., None]) + h4[:, None] * sp[..., None])[::-1], 0, KEY + GLYPH, W, STRIP)
        inner = [b for b in beats if s + fps * .8 < b < e - fps * .8][::2]
        words.append(Word(c.out(), [0, *[(b - s) / fps * px for b in inner], W]))
    return words


# ------------------------------------------------------------------- genome
BASES = {"A": BLUE, "C": ORANGE, "G": AQUA, "T": WINE}
KD = dict(zip("IVLFCMAGTSWYPHEQDNKR", [4.5, 4.2, 3.8, 2.8, 2.5, 1.9, 1.8, -.4, -.7, -.8, -.9, -1.3, -1.6, -3.2, -3.5, -3.5, -3.5, -3.5, -3.9, -4.5]))
_AA = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"
CODE = {a + b + c: _AA[i * 16 + j * 4 + k] for i, a in enumerate("TCAG") for j, b in enumerate("TCAG") for k, c in enumerate("TCAG")}
CODE.update(AGA="*", AGG="*", ATA="M", TGA="W")  # vertebrate mitochondria
COMP = str.maketrans("ACGTN", "TGCAN")


def genom(data: Path) -> Board:
    gb = (data / "genom/mensch-mitochondrium-NC_012920.gb").read_text()
    head, origin = gb.split("ORIGIN", 1)
    seq = re.sub(r"[^acgtn]", "", origin).upper()
    N = len(seq)
    feats = []
    for part in re.split(r"\n     (?=\S)", head.split("FEATURES", 1)[1]):
        m = re.match(r"(tRNA|rRNA|CDS|D-loop)\s+(\S+)", part)
        if not m:
            continue
        a = [int(x) for x in re.findall(r"\d+", m[2])]
        g = re.search(r'/gene="([^"]+)"', part)
        product = re.search(r'/product="([^"]+)"', part)
        kind = m[1]
        spans = [(1, a[3]), (a[0], a[1])] if kind == "D-loop" else [(a[0], a[-1])]
        for s, e in spans:
            feats.append((s - 1, e, kind, "complement" in m[2], g[1] if g else "", product[1] if product else ""))
    feats.sort()
    # one word per feature; the few bases between them go to the one before
    words, kinds, starts = [], np.zeros(N, int), []
    order = {"CDS": 0, "rRNA": 1, "tRNA": 2, "D-loop": 3}
    kind_color = [rgb("#35302c"), rgb("#8f8579"), rgb("#eda100"), rgb("#cfc5b6")]
    end = 0
    cut = []
    for s, e, *rest in feats:
        s = max(s, end)
        if e <= s:
            continue
        cut.append((s, e, *rest))
        end = e
    for i, (s, e, kind, rev, gene, product) in enumerate(cut):
        if i == 0:
            s = 0
        e = cut[i + 1][0] if i + 1 < len(cut) else N
        kinds[s:e] = order[kind]
        starts.append(s)
        words.append(genome_word(seq, s, e, kind, rev, gene, product, kind_color[order[kind]], next(f for f in feats if f[4] == gene and f[2] == kind) if kind == "CDS" else None))
    base = np.array([BASES.get(b, MUTED) for b in seq])
    strip = np.empty((56, N, 3))
    strip[:22] = np.array(kind_color)[kinds][None]
    strip[22:] = base[None]
    track = 10000
    gaps = [(s / N, 1.2) for s, (_, _, k, *_r) in zip(starts, cut) if s and k in ("CDS", "rRNA", "D-loop")]
    dna = np.cumsum([{"G": 1, "C": -1}.get(b, 0) for b in seq])
    n = {k: sum(1 for c in cut if c[2] == k) for k in order}
    return Board(
        "2-genom", "Genom: die Mitochondrien-DNA des Menschen",
        f"Vollständig: {N} Basen (NCBI NC_012920.1). {n['CDS']} Protein-Gene, {n['rRNA']} rRNA, {n['tRNA']} tRNA. Die tRNAs stehen wie Satzzeichen zwischen den Genen.",
        [("Wort", "Ein Gen. Trennstelle: alle 90 Basen = 30 Codons, nie mitten im Codon."),
         ("Schlüsselbild", "Protein-Gene: oben wasserabweisend (dunkel), unten wasserliebend (hell). Ein hoher dunkler Hügel ist meist ein Stück, das durch die Membran geht. Großer Buchstabe: die Aminosäure, die diese tRNA bringt. RNA und Kontrollregion: G gegen C aufsummiert."),
         ("Kleine Bilder", "„Chaos-Game“-Punktbild der Basenfolge je Spalte."),
         ("Streifen", "Eine Pixelspalte je Base, darunter der GC-Anteil."),
         ("Richtung", "← im Namen: vom Gegenstrang gelesen.")],
        [Chapter("Das ganze Molekül, Base 1 bis 16 569 (ein Ring, aufgeschnitten in der Kontrollregion)", words)],
        [("Außen die Art des Abschnitts, innen die Basen. Das Molekül ist ein Ring; als Spirale hat es einen Anfang.", spiral_of(fit(strip, track, 56), gaps))],
        key=[(kind_color[0], "Protein-Gen"), (kind_color[1], "rRNA"), (kind_color[2], "tRNA"), (kind_color[3], "Kontrollregion"), (BLUE, "Streifen: Base A"), (ORANGE, "Streifen: Base C"), (AQUA, "Streifen: Base G"), (WINE, "Streifen: Base T")],
        word_h=128)


def genome_word(seq, s, e, kind, rev, gene, product, color, cds):
    W = e - s
    c = Canvas(W)
    part = seq[s:e]
    mid = 82
    if kind == "CDS":
        cs, ce = cds[0], cds[1]
        code = seq[cs:ce]
        if rev:
            code = code.translate(COMP)[::-1]
        aa = "".join(CODE.get(code[i:i + 3], "X") for i in range(0, len(code) - 2, 3))
        kd = np.array([KD.get(a, 0) for a in aa])
        win = np.hanning(13)[1:-1]
        curve = np.convolve(np.pad(kd, 5, "edge"), win / win.sum(), "valid")
        pos = np.arange(len(kd)) * 3 + 1.5
        xs = (ce - cs - pos if rev else pos) + cs - s
        order = np.argsort(xs)
        xs, curve = xs[order], curve[order]
        gx = np.arange(0, W * 2) / 2
        gy = np.interp(gx, xs, curve, left=0, right=0) * 17
        for sign, col in ((1, rgb("#57504a")), (-1, rgb("#c4b8a6"))):
            h = np.clip(gy * sign, 0, 66)
            c.poly(np.vstack([np.column_stack([gx, mid - sign * h]), [[gx[-1], mid], [0, mid]]]), col)
        c.line([(0, mid), (W, mid)], INK, .6)
    elif kind in ("rRNA", "D-loop"):
        walk = np.cumsum([{"G": 1, "C": -1}.get(b, 0) for b in part]).astype(float)
        walk -= np.linspace(walk[0], walk[-1], len(walk))
        k = 46 / max(8, np.abs(walk).max())
        c.line([(0, mid), (W, mid)], GRID, 1)
        c.line(np.column_stack([np.arange(W), mid - walk * k]), color * .75, 2)
    # base picture per column of 90 bases
    n = max(1, round(W / 90))
    for g in range(n):
        a, b = W * g // n, W * (g + 1) // n
        size = min(50, (b - a) - 4)
        x0, y0 = (a + b) / 2 - size / 2, KEY + (GLYPH - size) / 2
        x = y = .5
        corner = {"A": (0, 1), "C": (0, 0), "G": (1, 0), "T": (1, 1)}
        c.line([(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size), (x0, y0)], GRID, 1)
        for base in part[a:b]:
            cx, cy = corner.get(base, (.5, .5))
            x, y = (x + cx) / 2, (y + cy) / 2
            c.dot(x0 + x * size, y0 + y * size, 1.3, BASES.get(base, MUTED))
    base = np.array([BASES.get(b, MUTED) for b in part])[None]
    c.image(np.repeat(base, 4, 0), 0, KEY + GLYPH, W, 34)
    gc = np.array([b in "GC" for b in part], float)
    k = min(31, len(gc))
    gc = np.convolve(gc, np.ones(k) / k, "same")
    c.image(heat((gc - .2) / .5)[None].repeat(2, 0), 0, KEY + GLYPH + 35, W, 11)
    c.poly([(0, 0), (W, 0), (W, 7), (0, 7)], color)
    img = c.out()
    if kind == "tRNA":
        letter = {"Leu": "L", "Ser": "S"}.get(product[5:8]) or {"Phe": "F", "Val": "V", "Ile": "I", "Gln": "Q", "Met": "M", "Trp": "W", "Ala": "A", "Asn": "N", "Cys": "C", "Tyr": "Y", "Asp": "D", "Lys": "K", "Gly": "G", "Arg": "R", "His": "H", "Glu": "E", "Thr": "T", "Pro": "P"}.get(product[5:8], "?")
        img = text_on(img, W / 2, mid, letter, 44, INK, True, "mm")
        if rev:
            img = text_on(img, W / 2, mid + 40, "←", 26, MUTED, False, "mm")
    else:
        label = {"D-loop": "Kontrollregion"}.get(kind, gene) + (" ←" if rev and kind == "CDS" else "")
        img = text_on(img, 5, 11, label, 24, INK, True)
    first = 90
    if cds:  # a line divides between codons, also where genes overlap or run backwards
        first += ((cds[1] if rev else cds[0]) - s - 90) % 3
    return Word(img, [0, *range(first, W - 45, 90), W])


# ---------------------------------------------------------------------- ECG
def read_mitdb(base: Path):
    raw = np.frombuffer(base.with_suffix(".dat").read_bytes(), np.uint8).reshape(-1, 3).astype(int)
    a = raw[:, 0] | ((raw[:, 1] & 0x0F) << 8)
    b = raw[:, 2] | ((raw[:, 1] & 0xF0) << 4)
    sig = np.stack([np.where(v > 2047, v - 4096, v) for v in (a, b)])
    ann = base.with_suffix(".atr").read_bytes()
    i, t, out = 0, 0, []
    while i + 1 < len(ann):
        word = ann[i] | ann[i + 1] << 8
        code, delta = word >> 10, word & 1023
        i += 2
        if word == 0:
            break
        if code == 59:
            t += ((ann[i] | ann[i + 1] << 8) << 16) | (ann[i + 2] | ann[i + 3] << 8)
            i += 4
        elif code == 63:
            out[-1][2] = ann[i:i + delta].split(b"\0")[0].decode()
            i += delta + delta % 2
        elif code in (60, 61, 62):
            pass
        else:
            t += delta
            out.append([t, code, ""])
    return (sig - 1024) / 200, out


def ekg(data: Path) -> Board:
    fs = 360
    sig, ann = read_mitdb(data / "ekg/mitdb-119")
    from scipy.ndimage import median_filter
    sig = np.stack([s - median_filter(s[::6], 121).repeat(6)[:len(s)] for s in np.pad(sig, ((0, 0), (0, 6 - sig.shape[1] % 6)))])
    beats = [(t, c) for t, c, _ in ann if c in (1, 5)]
    rhythm = [(t, aux) for t, c, aux in ann if aux.startswith("(")]
    nn, nv = sum(c == 1 for _, c in beats), sum(c == 5 for _, c in beats)
    names = {"(N": "Normaler Rhythmus mit einzelnen Extraschlägen", "(B": "Bigeminus: jeder zweite Schlag ist ein Extraschlag", "(T": "Trigeminus: jeder dritte Schlag ist ein Extraschlag"}
    px = 150
    chapters, seen = [], set()
    times = np.array([t for t, _ in beats])
    edge = lambda i: int(times[i] - .36 * (times[i] - times[i - 1])) if i else int(times[0] - 100)
    longest = {}
    for (t, r), nxt in zip(rhythm, [*rhythm[1:], (sig.shape[1], "")]):
        if nxt[0] - t > longest.get(r, (0, 0))[1]:
            longest[r] = (t, nxt[0] - t)
    for r, (t, length) in sorted(longest.items(), key=lambda kv: kv[1][0]):
        i = int(np.searchsorted(times, t + 50))
        stop = int(np.searchsorted(times, t + min(length, 22 * fs)))
        words, group = [], []
        while i < min(stop, len(beats) - 2):
            group.append(i)
            if beats[i][1] == 5 or len(group) == 5:
                words.append(ecg_word(sig, beats, group, edge, fs, px))
                group = []
            i += 1
        if group:
            words.append(ecg_word(sig, beats, group, edge, fs, px))
        chapters.append(Chapter(f"{names.get(r, r)}  (ab Minute {int(t / fs / 60)}:{int(t / fs) % 60:02d})", words))
    # spiral: one column per beat, its height the time to the next beat
    W, Hs = 10000, 56
    strip = np.empty((Hs, W, 3))
    strip[:] = PAPER * .96
    total = sig.shape[1]
    for i, (t, c) in enumerate(beats[:-1]):
        x0, x1 = int(t / total * W), max(int(t / total * W) + 1, int(times[i + 1] / total * W) - 1)
        h = int(np.clip((times[i + 1] - t) / fs / 1.6, .1, 1) * Hs)
        strip[Hs - h:, x0:x1] = ORANGE if c == 5 else BLUE
    gaps = [(t / total, 3) for t, _ in rhythm[1:]]
    return Board(
        "3-ekg", "EKG: ein Herz, 30 Minuten",
        f"MIT-BIH Arrhythmia Database, Aufzeichnung 119 (PhysioNet). {nn} normale Schläge, {nv} Extraschläge, von Ärzten annotiert.",
        [("Wort", "Schläge bis zum nächsten Extraschlag, höchstens fünf. Trennstelle: zwischen zwei Schlägen."),
         ("Absatz / Kapitel", "Der ärztlich annotierte Rhythmus (normal, Bigeminus, Trigeminus)."),
         ("Schlüsselbild", "Die Herzstromkurve, Ableitung MLII, kräftig; V1 dünn."),
         ("Kleine Bilder", "Phasenbild je Schlag: Spannung gegen Spannung 40 ms später. Ein gesunder Schlag ist eine schmale Schleife, ein Extraschlag eine weite."),
         ("Streifen", "Beide Ableitungen als Farbe: orange positiv, blau negativ.")],
        chapters, [("30 Minuten, ein Strich je Schlag. Höhe = Zeit bis zum nächsten Schlag. Lücken = Rhythmuswechsel.", spiral_of(strip, gaps))],
        key=[(BLUE, "normaler Schlag"), (ORANGE, "Extraschlag (PVC)")], word_h=118)


def ecg_word(sig, beats, group, edge, fs, px):
    s, e = edge(group[0]), edge(group[-1] + 1)
    W = (e - s) / fs * px
    c = Canvas(W)
    xs = np.arange(e - s) / fs * px
    mid, k = 100, 27
    c.line([(0, mid), (W, mid)], GRID, 1)
    c.line(np.column_stack([xs, np.clip(mid - sig[1, s:e] * k, 2, KEY - 2)]), rgb("#b5aca0"), 1)
    for i in group:
        a, b = edge(i), edge(i + 1)
        color = ORANGE if beats[i][1] == 5 else BLUE
        x = (np.arange(a, b + 1) - s) / fs * px
        c.line(np.column_stack([x, mid - sig[0, a:b + 1] * k]), color, 2.4)
        seg, lag = sig[0, a:b], 14
        cx, cy = (x[0] + x[-1]) / 2, KEY + GLYPH / 2 + 9
        c.line(np.column_stack([cx - 8 + seg[:-lag] * 11, cy + 2 - seg[lag:] * 11]), color, 1.5)
    top = diverging(sig[0, s:e] / 1.0)[None].repeat(2, 0)
    low = diverging(sig[1, s:e] / 1.0)[None].repeat(2, 0)
    c.image(top, 0, KEY + GLYPH, W, 23)
    c.image(low, 0, KEY + GLYPH + 23, W, 23)
    return Word(c.out(), [0, *[(edge(i) - s) / fs * px for i in group[1:]], W])


# ------------------------------------------------------- gravitational wave
def gw(data: Path) -> Board:
    from scipy.signal import welch
    with gzip.open(data / "gravitationswelle/GW150914-H1.txt.gz", "rt") as fh:
        x = np.array([float(ln) for ln in fh if ln.strip() and not ln.startswith("#")])
    fs, n = 4096, len(x)
    win = np.ones(n)
    ramp = np.hanning(fs)
    win[:fs // 2], win[-fs // 2:] = ramp[:fs // 2], ramp[-fs // 2:]
    X = np.fft.rfft((x - x.mean()) * win)
    f = np.fft.rfftfreq(n, 1 / fs)
    pf, psd = welch(x, fs, nperseg=4 * fs, average="median")
    Xw = X / np.sqrt(np.interp(f, pf, psd) * fs / 2)
    band = (f > 35) & (f < 350)
    white = np.fft.irfft(Xw * band, n) / np.std(np.fft.irfft(Xw * band, n)[2 * fs:-2 * fs])
    freqs = np.geomspace(28, 420, 72)
    E = np.empty((72, n // 8))
    for i, f0 in enumerate(freqs):
        g = np.exp(-((f - f0) / (f0 / 7)) ** 2)
        full = np.zeros(n, complex)
        full[:len(Xw)] = Xw * g
        e = np.abs(np.fft.ifft(full)) ** 2
        e = e[::8]
        E[i] = e / np.median(e[fs // 4:-fs // 4])
    peak = np.argmax(np.where((np.arange(n) > 12 * fs) & (np.arange(n) < 19 * fs), np.abs(white), 0)) / fs
    print(f"gw: lauteste Stelle bei {peak:.3f} s, |x| = {np.abs(white[int(peak * fs)]):.1f} sigma", flush=True)
    word = lambda a, b, px: gw_word(white, E, fs, a, b, px)
    ev0, ev1 = peak - .20, peak + .045
    chapters = [
        Chapter("Drei Sekunden in gleichem Maßstab: das Ereignis ist ein kurzes Wort", [word(peak - 1.5, ev0, 700), word(ev0, ev1, 700), word(ev1, peak + 1.3, 700)]),
        Chapter("Dasselbe Ereignis, 12,5-fach gedehnt (0,245 s): zwei Schwarze Löcher verschmelzen", [word(ev0, ev1, 8750)]),
        Chapter("Zum Vergleich: gleich langes, gleich gedehntes Rauschen vier Sekunden davor", [word(ev0 - 4, ev1 - 4, 8750)]),
    ]
    v = np.clip((E[:, fs // 8 * 2:-fs // 8 * 2] - 3) / 28, 0, 1) ** .6
    total = v.shape[1]
    t = lambda sec: (sec * fs / 8 - fs // 8 * 2) / total
    return Board(
        "4-gravitationswelle", "Gravitationswelle: GW150914",
        "LIGO Hanford, 32 Sekunden, 4096 Messungen je Sekunde (GWOSC, CC BY 4.0). Das erste direkt gemessene Ereignis, 14. September 2015.",
        [("Wort", "Rauschen, Ereignis, Rauschen. Die Grenzen liegen hier fest um die lauteste Stelle; im Werkzeug müsste sie ein Detektor finden."),
         ("Schlüsselbild", "Energie über Zeit und Tonhöhe (28–420 Hz) als Schatten, darüber die gemessene Schwingung, vom Rauschgrund bereinigt."),
         ("Kleine Bilder", "Phasenbild: Schwingung gegen Schwingung 3 ms später. Rauschen bleibt ein Knäuel, das Signal öffnet sich zu großen Schleifen."),
         ("Streifen", "Energie je Frequenz."),
         ("Was man lernt", "Gleiche Zeit = gleiche Länge versagt hier: Das Wichtige ist 0,2 von 32 Sekunden. Die Dehnung muss je Wort einstellbar sein.")],
        chapters, [("Die ganzen 32 Sekunden (30 s nach Beschnitt der Ränder). Der dunkle Haken zwischen den zwei Lücken ist das Ereignis.", spiral_of(fit(heat(v, INK, TRACK)[::-1], 9000, 56), [(t(ev0 - .06), 3), (t(ev1 + .06), 3)]))],
        word_h=132)


def gw_word(white, E, fs, a, b, px):
    W = (b - a) * px
    c = Canvas(W)
    s, e = int(a * fs), int(b * fs)
    v = np.clip((E[:, s // 8:e // 8] - 2) / 30, 0, 1) ** .6
    c.image(heat(v * .85, ORANGE)[::-1], 0, 0, W, KEY)
    xs = np.arange(e - s) / fs * px
    c.line(np.column_stack([xs, np.clip(KEY / 2 - white[s:e] * 9, 2, KEY - 2)]), INK, 2.4 if px > 1000 else .8)
    n = max(1, round(W / 72))
    for g in range(n):
        p, q = s + (e - s) * g // n, s + (e - s) * (g + 1) // n
        seg, lag = white[p:q + 12], 12
        cx, cy = (g + .5) * W / n, KEY + GLYPH / 2
        if W > 40:
            c.line(np.column_stack([cx + np.clip(seg[:-lag] * 4, -28, 28), cy - np.clip(seg[lag:] * 4, -28, 28)]), BLUE, 1)
    c.image(heat(v)[::-1], 0, KEY + GLYPH, W, STRIP)
    cols = max(1, round(W / 150))
    return Word(c.out(), [W * i / cols for i in range(cols + 1)])


# -------------------------------------------------------------- light curve
def kepler(data: Path) -> Board:
    from astropy.io import fits
    period, t0 = 2.204735, 2454954.357462 - 2454833
    T, F = [], []
    quarters = []
    for p in sorted((data / "exoplanet").glob("*_llc.fits")):
        with fits.open(p) as h:
            d = h[1].data
            t, fl = np.array(d["TIME"], float), np.array(d["PDCSAP_FLUX"], float)
        ok = np.isfinite(t) & np.isfinite(fl)
        t, fl = t[ok], fl[ok]
        phase = ((t - t0) / period + .25) % 1
        calm = np.abs(phase - .25) > .05
        # slow drift of star and telescope, taken from outside the transits
        trend = np.empty(len(t))
        for i, x in enumerate(t):
            near = calm & (np.abs(t - x) < period * 1.5)
            trend[i] = np.median(fl[near])
        T.append(t)
        F.append((fl / trend - 1) * 1e6)
        quarters.append((t[0], t[-1]))
    T, F = np.concatenate(T), np.concatenate(F)
    cyc = (T - t0) / period + .25
    k0, k1 = int(np.floor(cyc.min())), int(np.ceil(cyc.max()))
    depth = -np.median(F[np.abs(cyc % 1 - .25) < .015])
    # folded: the mean orbit
    bins = 110
    ph = (cyc % 1 * bins).astype(int)
    folded = np.array([np.median(F[ph == i]) for i in range(bins)])
    night, day = np.median(F[(np.abs(cyc % 1 - .25) > .05) & (np.abs(cyc % 1 - .25) < .08)]), np.median(F[np.abs(np.abs(cyc % 1 - .75) - .08) < .02])
    ecl = np.median(F[np.abs(cyc % 1 - .75) < .02])
    print(f"kepler: {k1 - k0} Umläufe, Transit {depth:.0f} ppm, vor der Bedeckung {day - night:.0f} ppm heller als neben dem Transit, Bedeckung {day - ecl:.0f} ppm", flush=True)
    chapters = []
    for q, (a, b) in enumerate(quarters[:3]):
        ks = [k for k in range(k0, k1) if t0 + (k - .25) * period >= a and t0 + (k + .75) * period <= b]
        chapters.append(Chapter(f"Messabschnitt Q{q}  ({len(ks)} ganze Umläufe, gezeigt {min(10, len(ks))})", [kepler_word(cyc, F, k, depth) for k in ks[:10]]))
    # a word made of all orbits: the mean
    reps = np.concatenate([[0.0], np.arange(bins) / bins + .5 / bins, [1.0]])
    chapters.append(Chapter("Gemittelt aus allen Umläufen: der Planet als Lichtquelle wird sichtbar", [kepler_word(reps, np.r_[folded[0], folded, folded[-1]], 0, depth, wide=2420, zoom=45)]))
    return Board(
        "5-exoplanet", "Astrophysik: ein Planet umkreist seinen Stern",
        f"Kepler-Lichtkurve des Sterns HAT-P-7 (MAST, CC0), Q0–Q2, alle 30 min ein Messwert. Ein Umlauf dauert 2,2047 Tage. Der Planet verdeckt {f'{depth / 1e4:.2f}'.replace('.', ',')} % des Lichts.",
        [("Wort", "Ein Umlauf des Planeten."),
         ("Kapitel", "Messabschnitt des Teleskops."),
         ("Schlüsselbild", "Helligkeit; der tiefe Einbruch ist der Vorübergang vor dem Stern."),
         ("Kleine Bilder", "Dieselbe Kurve, 15-fach vergrößert (gemittelt: 45-fach). Das Licht des Planeten selbst, mit Phasen wie der Mond. Bei 3/4 des Wortes verschwindet er hinter dem Stern: Es wird dunkler."),
         ("Streifen", "Helligkeit als Farbe, vergrößert: orange heller, blau dunkler, schwarz Vorübergang, grau keine Messung."),
         ("Was man lernt", "Bei einer festen Periode muss die Spirale eine Windung je Umlauf haben. Dann fällt Gleiches auf Gleiches.")],
        chapters,
        [("Eine Windung = ein Umlauf. Der Vorübergang steht als schwarze Speiche still, die Planetenphasen werden zu Sektoren.", period_spiral(cyc, F, k0, k1)),
         ("Zum Vergleich die Spirale der App (gleiche Zeit = gleiche Länge): Das Muster zerfällt in Striche.", spiral_of(kepler_strip(cyc, F, k0, k1)))],
        word_h=118)


def flux_color(v):
    c = diverging(v / 130)
    dark = np.clip((-v - 400) / 3000, 0, 1)[..., None]
    return c * (1 - dark) + INK * dark


def kepler_strip(cyc, F, k0, k1):
    W = 9000
    x = ((cyc - k0) / (k1 - k0) * W).astype(int).clip(0, W - 1)
    v = np.full(W, np.nan)
    v[x] = F
    ok = np.flatnonzero(np.isfinite(v))
    idx = np.arange(W)
    near = ok[np.clip(np.searchsorted(ok, idx), 0, len(ok) - 1)]
    col = flux_color(v[near])
    col[np.abs(near - idx) > 12] = GRID
    return np.repeat(col[None], 8, 0)


def period_spiral(cyc, F, k0, k1, size=1400):
    turns = k1 - k0
    yy, xx = np.mgrid[0:size, 0:size] + .5
    dx, dy = xx - size / 2, yy - size / 2
    r = np.hypot(dx, dy) / (size / 2)
    ang = (np.arctan2(dx, -dy) / (2 * np.pi)) % 1
    outer, inner = .98, .14
    pitch = (outer - inner) / turns
    k = np.floor((outer - r) / pitch - ang)
    c = k + ang
    edge = ((outer - r) / pitch - ang) % 1
    inside = (c >= 0) & (c < turns) & (k >= 0)
    order = np.argsort(cyc)
    cs, fs_ = cyc[order], F[order]
    look = k0 + c
    j = np.clip(np.searchsorted(cs, look), 1, len(cs) - 1)
    j = np.where(np.abs(cs[j] - look) < np.abs(cs[j - 1] - look), j, j - 1)
    missing = np.abs(cs[j] - look) > .03
    smooth = np.convolve(fs_, np.ones(3) / 3, "same")
    v = np.where(np.abs(fs_) > 600, fs_, smooth)
    col = flux_color(v[j])
    col[missing] = GRID
    col[edge < .06] = PAPER
    out = np.dstack([col, inside * 255.0]).clip(0, 255).astype(np.uint8)
    return cv2.resize(out, (980, 980), interpolation=cv2.INTER_AREA)


def kepler_word(cyc, F, k, depth, wide=440, zoom=15):
    W = wide
    sel = (cyc >= k) & (cyc <= k + 1)
    x, v = (cyc[sel] - k) * W, F[sel]
    o = np.argsort(x)
    x, v = x[o], v[o]
    c = Canvas(W)
    y = 22 - v / depth * 105
    for piece in np.split(np.arange(len(x)), np.flatnonzero(np.diff(x) > W * .06) + 1):
        if len(piece) < 2:
            continue
        c.line(np.column_stack([x[piece], y[piece]]), INK, 2.2)
        sm = np.convolve(np.pad(np.clip(v[piece], -400, 400), 2, "edge"), np.ones(5) / 5, "valid")
        gy = KEY + 30 - np.clip(sm * 105 / depth * zoom, -28, 28)
        calm = np.abs(x[piece] / W - .25) > .055
        for run in np.split(np.arange(len(piece)), np.flatnonzero(np.diff(calm.astype(int))) + 1):
            if len(run) > 1 and calm[run[0]]:
                c.line(np.column_stack([x[piece][run], gy[run]]), ORANGE, 1.6)
        for px_, vy in zip(x[piece], y[piece]):
            c.dot(px_, vy, 1.6, BLUE)
    c.line([(0, KEY + 30), (W, KEY + 30)], GRID, .8)
    gx = np.arange(int(W))
    j = np.clip(np.searchsorted(x, gx), 0, len(x) - 1)
    col = flux_color(v[j])
    col[np.abs(x[j] - gx) > W * .04] = GRID
    c.image(col[None].repeat(2, 0), 0, KEY + GLYPH, W, STRIP)
    return Word(c.out(), [0, W / 2, W])  # not at 1/4: that is the transit


# --------------------------------------------------------------------- CERN
def cern(data: Path) -> Board:
    rows = []
    with open(data / "cern/Dimuon_DoubleMu.csv") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append([float(r[k]) for k in ("M", "px1", "py1", "px2", "py2", "phi1", "phi2", "eta1", "eta2", "Run", "Event")])
            except ValueError:
                continue
    D = np.array(rows)
    D = D[np.isfinite(D).all(1)]
    D = D[np.argsort(D[:, 0], kind="stable")]
    M = D[:, 0]
    n = len(M)
    edges = [(M[0], ""), (.70, "ρ/ω"), (.86, ""), (.98, "φ"), (1.06, ""), (2.9, "J/ψ"), (3.3, ""), (3.6, "ψ′"), (3.78, ""), (9.15, "Υ(1S)"), (9.75, "Υ(2S)"), (10.18, "Υ(3S)"), (10.55, ""), (80, "Z"), (100, "")]
    print(f"cern: {n} Ereignisse, {M[0]:.2f}–{M[-1]:.2f} GeV", flush=True)
    per_px = 14
    words, gaps, spans = [], [], []
    logM = np.log(M)
    for (lo, name), nxt in zip(edges, [*edges[1:], (M[-1] + 1, "")]):
        a, b = np.searchsorted(M, [lo, nxt[0]])
        if b - a < 30:
            continue
        words.append(cern_word(D, a, b, name, per_px))
        spans.append((a, b, name))
        if a:
            gaps.append((a / n, 2.4))
    ph = cern_strip(D, 0, n, 9000)
    strip = np.concatenate([np.empty((20, 9000, 3)), ph])
    for a, b, name in spans:
        strip[:20, int(a / n * 9000):int(b / n * 9000)] = ORANGE if name else rgb("#cfc7ba")
    # the same events in the order they were recorded
    O = np.lexsort((D[:, 10], D[:, 9]))
    inside = np.zeros(n)
    for a, b, name in spans:
        if name:
            inside[a:b] = 1
    share = inside[O]
    col = np.array([share[i * n // 9000:(i + 1) * n // 9000].mean() for i in range(9000)])
    recorded = np.concatenate([(rgb("#cfc7ba") * (1 - col[:, None]) + ORANGE * col[:, None])[None].repeat(20, 0), cern_strip(D[O], 0, n, 9000)])
    runs = np.unique(D[:, 9])
    print("cern: Läufe", len(runs), flush=True)
    return Board(
        "6-cern", "CERN: hunderttausend Myonenpaare",
        f"CMS Open Data, Datensatz 545 (CC0). {n} Ereignisse mit zwei Myonen, {f'{M[0]:.1f}'.replace('.', ',')}–{M[-1]:.0f} GeV. Ereignisse haben keine natürliche Reihenfolge; hier geordnet nach Masse.",
        [("Wort", "Massenbereich: eine Resonanz (benanntes Teilchen) oder das Kontinuum dazwischen; Grenzen nach den bekannten Massen. Breite = Zahl der Ereignisse."),
         ("Schlüsselbild", "Wie viele Ereignisse je Massenintervall, log. Orange: ein Teilchen. Für jedes Wort ist die Massenachse gedehnt."),
         ("Kleine Bilder", "Je 30 Ereignisse quer zum Strahl: die Flugbahnen der beiden Myonen."),
         ("Streifen", "Winkel zwischen den Myonen (unten 0°, oben 180°). Schwere Teilchen wie das Z: meist Rücken an Rücken."),
         ("Was man lernt", "Die Ordnung ist eine Entscheidung. Nach Masse geordnet lesen wir Teilchen; in der Reihenfolge der Aufnahme sieht jede Stelle etwa gleich aus.")],
        [Chapter("Alle Ereignisse, von leicht nach schwer", words)],
        [("Alle Ereignisse, nach Masse geordnet. Farbband außen: orange = Teilchen. Darunter der Winkel zwischen den Myonen.", spiral_of(strip, gaps)),
         ("Dieselben Ereignisse in der Reihenfolge ihrer Aufnahme.", spiral_of(recorded))],
        key=[(ORANGE, "Resonanz (Teilchen)"), (rgb("#cfc7ba"), "Kontinuum")], word_h=128)


def cern_strip(D, a, b, width):
    dphi = np.abs((D[a:b, 5] - D[a:b, 6] + np.pi) % (2 * np.pi) - np.pi) / np.pi
    x = (np.arange(b - a) / (b - a) * width).astype(int)
    h, _, _ = np.histogram2d(dphi, x, bins=(24, np.arange(width + 1)), range=None if False else [[0, 1], [0, width]])
    kernel = np.ones(max(1, min(25, width // 8)))
    h = np.array([np.convolve(r, kernel / len(kernel), "same") for r in h])
    h /= h.sum(0, keepdims=True) + 1e-9
    return heat(np.clip(h / .4, 0, 1) ** .7)[::-1].repeat(2, 0)


def cern_word(D, a, b, name, per_px):
    W = max(60, (b - a) / per_px)
    c = Canvas(W)
    m = D[a:b, 0]
    color = ORANGE if name else rgb("#9c9284")
    bins = max(12, int(W / 5))
    log = m[-1] / m[0] > 1.5
    e = np.geomspace(m[0], m[-1] + 1e-6, bins + 1) if log else np.linspace(m[0], m[-1] + 1e-6, bins + 1)
    h, _ = np.histogram(m, e)
    dens = h / np.diff(np.log(e))  # events per relative mass step: one scale for all words
    y = KEY - 4 - np.clip((np.log10(dens + 1) - 3.0) / (5.75 - 3.0), 0, 1) * (KEY - 50)
    xs = np.linspace(0, W, bins + 1)
    for i in range(bins):
        c.poly([(xs[i] + .4, KEY), (xs[i] + .4, y[i]), (xs[i + 1] - .4, y[i]), (xs[i + 1] - .4, KEY)], color)
    n = max(1, round(W / 60))
    for g in range(n):
        p = a + (b - a) * g // n
        ev = D[p:p + 30]
        cx, cy = (g + .5) * W / n, KEY + GLYPH / 2
        c.ring(cx, cy, 27)
        for r in ev:
            for px_, py_ in ((r[1], r[2]), (r[3], r[4])):
                pt = math.hypot(px_, py_)
                L = 27 * min(1, math.log1p(pt) / math.log1p(60))
                c.line([(cx, cy), (cx + px_ / pt * L, cy - py_ / pt * L)], color, .8)
    c.image(cern_strip(D, a, b, max(20, int(W))), 0, KEY + GLYPH, W, STRIP)
    img = c.out()
    if name:
        img = text_on(img, 4, 0, name, 25, INK, True)
    if W > 200:
        img = text_on(img, 4, 30 if name else 4, f"{m[0]:.1f}–{m[-1]:.1f} GeV".replace(".", ","), 20, MUTED)
    cols = max(1, round(W / 120))
    return Word(img, [W * i / cols for i in range(cols + 1)])


BOARDS = {"musik": musik, "genom": genom, "ekg": ekg, "gw": gw, "kepler": kepler, "cern": cern}

if __name__ == "__main__":
    data_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    for which in sys.argv[3:] or BOARDS:
        render(BOARDS[which](data_dir), out_dir)
