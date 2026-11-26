"""Clip pictures of other kinds than film (docs/konzept-sequenzarten.md):
their analysis drew one picture per word, linear in position along its
width. A clip of any other range is put together from them -- cut where the
range begins and ends, joined where it runs over several -- and keeps the
words' places where it may be divided."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class Word:
    start: int
    end: int
    path: Path
    breaks: tuple[int, ...]
    """x of the places a line may divide it, 0 and its width included."""
    bands: tuple[tuple[str, str, Path], ...] = ()
    """(band, option, picture) of every band in every option, top to bottom
    and the first option first: what the word looks like with other
    choices (a clip's attributes)."""

    def picture(self, choice: dict[str, str] | None = None):
        """The word drawn with these choices; the others in their first option."""
        if not choice or not self.bands:
            image = cv2.imread(str(self.path), cv2.IMREAD_COLOR)
            if image is None:
                raise FileNotFoundError(self.path)
            return image
        order = list(dict.fromkeys(b for b, _, _ in self.bands))
        rows = []
        for band in order:
            options = [(o, p) for b, o, p in self.bands if b == band]
            path = dict(options).get(choice.get(band, ""), options[0][1])
            image = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if image is None:
                raise FileNotFoundError(path)
            rows.append(image)
        width = rows[0].shape[1]
        return np.concatenate([r if r.shape[1] == width else cv2.resize(r, (width, r.shape[0])) for r in rows], axis=0)

    @property
    def width(self) -> int:
        return self.breaks[-1]

    def x(self, position: int) -> float:
        return (min(self.end, max(self.start, position)) - self.start) / (self.end - self.start) * self.width


def plan(words: list[Word], start: int, end: int) -> list[tuple[Word, float, float]]:
    """(word, from x, to x) of the words the range runs over, in order."""
    out = []
    for w in sorted(words, key=lambda w: w.start):
        if w.end > start and w.start < end:
            out.append((w, w.x(start), w.x(end)))
    return out


def breaks_of(pieces: list[tuple[Word, float, float]]) -> list[int]:
    """Where the new picture may be divided: the words' own places inside
    the range, and where one word gives way to the next."""
    found, offset = [0], 0.0
    for w, a, b in pieces:
        found += [round(offset + x - a) for x in w.breaks if a < x < b]
        offset += b - a
        found.append(round(offset))
    widths = sorted(set(found))
    return [x for i, x in enumerate(widths) if i == 0 or x - widths[i - 1] >= 2 or x == widths[-1]]


def parse_variant(key: str) -> dict[str, str]:
    """"harmonie=uhr;noten=stimmen" -> {"harmonie": "uhr", "noten": "stimmen"}"""
    return dict(part.split("=", 1) for part in key.split(";") if "=" in part)


def compose(words: list[Word], start: int, end: int, target: Path, variant: str = "") -> dict:
    """Draws the clip [start, end) to `target`, with the choices of
    `variant`; returns what its derivative says."""
    choice = parse_variant(variant)
    pieces = plan(words, start, end)
    if not pieces:
        raise ValueError(f"no word covers {start}..{end}")
    images = []
    for w, a, b in pieces:
        im = w.picture(choice)
        left = int(np.floor(a))
        right = min(im.shape[1], max(left + 1, int(np.ceil(b))))
        images.append(im[:, left:right])
    height = images[0].shape[0]
    out = np.concatenate([i if i.shape[0] == height else cv2.resize(i, (i.shape[1], height)) for i in images], axis=1)
    target.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(target), out, [cv2.IMWRITE_WEBP_QUALITY, 88])
    breaks = breaks_of(pieces)
    breaks = [*breaks[:-1], out.shape[1]] if len(breaks) > 1 else [0, out.shape[1]]
    out_extra = {"start_ms": start, "end_ms": end, "breaks": breaks, "height": height}
    return {**out_extra, "variant": variant} if variant else out_extra
