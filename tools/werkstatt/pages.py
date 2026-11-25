"""Bars of a scanned score: systems and bar lines on every page.

    python -I pages.py SCORE.pdf OUT.json [first page] [last page] [folder to look at]

A bar line runs through a whole group of staves, and at the same place
through the others; no stem, no slur does. Nothing else is read: which bar is where, so that what is
written above it (OCR, or read by eye) gets a bar number.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

DPI = 200


def straight(ink):
    """Turned so that the staff lines lie level."""
    best, angle = -1, 0.0
    small = cv2.resize(ink, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
    h, w = small.shape
    for a in np.arange(-1.2, 1.21, .1):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1)
        p = cv2.warpAffine(small, M, (w, h)).sum(1).astype(float)
        s = np.sum(np.diff(p) ** 2)
        if s > best:
            best, angle = s, a
    M = cv2.getRotationMatrix2D((ink.shape[1] / 2, ink.shape[0] / 2), angle, 1)
    return cv2.warpAffine(ink, M, (ink.shape[1], ink.shape[0]))


def line_gap(ink):
    """Distance of two staff lines: the commonest way from one to the next."""
    col = ink[:, ink.shape[1] // 8:-ink.shape[1] // 8:7] > 0
    gaps = []
    for c in col.T:
        starts = np.flatnonzero(np.diff(c.astype(int)) == 1)
        gaps.extend(np.diff(starts))
    gaps = np.array([g for g in gaps if 5 <= g <= ink.shape[0] / 45])
    return int(np.argmax(np.bincount(gaps))) if len(gaps) > 50 else 0


def window(M, r):
    """Per row, whether there is ink within r columns."""
    return cv2.dilate(M, np.ones((1, 2 * r + 1), np.uint8))


def systems(ink, gap):
    """(top, bottom, left): where one line at the left joins several staves."""
    h, w = ink.shape
    tall = cv2.morphologyEx(window(ink, 1), cv2.MORPH_OPEN, np.ones((int(6.5 * gap), 1), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(tall)
    edges = sorted((int(s[1]), int(s[1] + s[3]), int(s[0])) for s in stats[1:] if s[3] > 8 * gap and s[2] < 2.5 * gap and s[0] < .3 * w)
    out = []
    for a, b, x in edges:  # the leftmost of those that overlap
        k = next((i for i, (p, q, _) in enumerate(out) if min(b, q) - max(a, p) > .3 * min(b - a, q - p)), None)
        if k is None:
            out.append((a, b, x))
        else:
            p, q, l = out[k]
            out[k] = (min(a, p), max(b, q), min(x, l) if min(b, q) - max(a, p) > .5 * (q - p) else l)
    return sorted(s for s in out if s[1] - s[0] > 8 * gap)


def bar_lines(ink, system, gap):
    """x of every bar line, the left edge not counted."""
    a, b, left = system
    part = ink[a:b]
    piano = b - a < 22 * gap  # two staves: the line crosses the space between
    long = cv2.morphologyEx(window(part, 1), cv2.MORPH_OPEN, np.ones((int((.82 if piano else 0) * (b - a)) or int(7.5 * gap), 1), np.uint8))
    cover = np.zeros(part.shape[1])
    near = window(long, 2)
    cover = (near > 0).mean(0)
    edge = cover[max(0, left - 6):left + int(3 * gap)].max(initial=0)
    if edge < .5:
        return []
    # where every staff is joined by its group: much of the height
    need = .8 if piano else max(.36, .48 * np.percentile(cover[cover > .3], 80) if (cover > .3).any() else 1)
    on = cover >= need
    on[:left + int(1.5 * gap)] = False
    xs = [(r[0] + r[-1]) / 2 for r in np.split(np.arange(len(on)), np.flatnonzero(np.diff(on.astype(int))) + 1) if len(r) and on[r[0]]]
    merged = []
    for x in xs:  # double bars and repeats are one
        if merged and x - merged[-1] < 2.6 * gap:
            merged[-1] = x
        else:
            merged.append(x)
    # bars are wider than a few notes
    return [x for x in merged if x > left + 5 * gap]


def page(image):
    ink = straight(cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1])
    ink = cv2.threshold(ink, 100, 255, cv2.THRESH_BINARY)[1]
    gap = line_gap(ink)
    out = []
    if gap:
        for s in systems(ink, gap):
            xs = bar_lines(ink, s, gap)
            if xs:
                out.append({"top": s[0], "bottom": s[1], "left": s[2], "bars": xs, "gap": gap})
    return whole(out, ink), ink


def whole(found, ink):
    """Groups of one system: the same bar lines, and at the left a line
    between them, if a broken one."""
    out = []
    for s in found:
        last = out[-1] if out else None
        if last and abs(s["left"] - last["left"]) < 4 * s["gap"]:
            between = ink[last["bottom"]:s["top"], max(0, s["left"] - s["gap"]):s["left"] + s["gap"]] > 0
            if s["bottom"] - s["top"] < 22 * s["gap"] and last["bottom"] - last["top"] < 22 * s["gap"] and len(found) > 3:
                between = between[:0]  # pages of small systems, not of one large one
            if not len(between) or between.any(1).mean() < .5:
                out.append(dict(s))
                continue
            few, many = sorted((last["bars"], s["bars"]), key=len)
            same = sum(min(abs(x - y) for y in many) < 1.3 * s["gap"] for x in few)
            if same >= .75 * len(few) and len(many) - same <= 2 and len(few) >= 2:
                last.update(bottom=s["bottom"], bars=many)
                continue
        out.append(dict(s))
    return out


def drawn(ink, found):
    """The page with what was found, to look at."""
    img = cv2.cvtColor(255 - ink, cv2.COLOR_GRAY2BGR)
    for s in found:
        cv2.rectangle(img, (s["left"], s["top"]), (int(max(s["bars"])), s["bottom"]), (200, 120, 0), 3)
        for x in s["bars"]:
            cv2.line(img, (int(x), s["top"] - 20), (int(x), s["bottom"] + 20), (0, 0, 255), 5)
    return cv2.resize(img, None, fx=.4, fy=.4, interpolation=cv2.INTER_AREA)


def strips(pdf: Path, pages, out: Path, above=5.5, below=1.5, per=14, width=1500):
    """What stands above every system, one below the other, with the number
    of its first bar (counted from `pages`), to read."""
    rows, bar, k = [], 1, 0
    with tempfile.TemporaryDirectory() as tmp:
        for p in pages:
            if not p["systems"]:
                continue
            subprocess.run(["pdftoppm", "-r", str(DPI), "-gray", "-f", str(p["page"]), "-l", str(p["page"]), str(pdf), f"{tmp}/p"], check=True)
            f = next(Path(tmp).glob("p*.pgm"))
            ink = straight(cv2.threshold(cv2.imread(str(f), cv2.IMREAD_GRAYSCALE), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1])
            f.unlink()
            for s in p["systems"]:
                a, b = max(0, int(s["top"] - above * s["gap"])), int(s["top"] + below * s["gap"])
                img = cv2.cvtColor(255 - ink[a:b], cv2.COLOR_GRAY2BGR)
                for i, x in enumerate([s["left"], *s["bars"][:-1]]):
                    cv2.putText(img, str(bar + i), (int(x) + 4, b - a - 6), 0, .9, (0, 0, 255), 2)
                cv2.putText(img, f"S{p['page']}", (4, 30), 0, .9, (0, 130, 0), 2)
                bar += len(s["bars"])
                h = int(img.shape[0] * width / img.shape[1])
                rows.append(cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA))
                rows.append(np.full((4, width, 3), (200, 160, 120), np.uint8))
    for i in range(0, len(rows), 2 * per):
        cv2.imwrite(str(out.with_name(f"{out.name}-{i // (2 * per):02d}.png")), np.vstack(rows[i:i + 2 * per]))
    return bar - 1


def read(pdf: Path, first=1, last=None, look=None):
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    count = int(next(l.split()[1] for l in info.splitlines() if l.startswith("Pages")))
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for n in range(first, (last or count) + 1):
            subprocess.run(["pdftoppm", "-r", str(DPI), "-gray", "-f", str(n), "-l", str(n), str(pdf), f"{tmp}/p"], check=True)
            f = next(Path(tmp).glob("p*.pgm"))
            found, ink = page(cv2.imread(str(f), cv2.IMREAD_GRAYSCALE))
            if look:
                cv2.imwrite(str(look / f"{pdf.stem[:12]}-{n:03d}.png"), drawn(ink, found))
            f.unlink()
            out.append({"page": n, "height": ink.shape[0], "width": ink.shape[1], "systems": found})
    return out


if __name__ == "__main__":
    a = sys.argv
    r = read(Path(a[1]), int(a[3]) if len(a) > 3 else 1, int(a[4]) if len(a) > 4 else None, Path(a[5]) if len(a) > 5 else None)
    Path(a[2]).write_text(json.dumps(r, default=float))
    for p in r:
        print(p["page"], [len(s["bars"]) for s in p["systems"]], end="  ")
    print("\nTakte", sum(len(s["bars"]) for p in r for s in p["systems"]))
