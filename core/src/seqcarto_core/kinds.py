"""The kinds of sequence there are -- the one list API, web (via GET
/api/kinds) and workers read (docs/konzept-sequenzarten.md, section 2).

A kind is described, not programmed: a TOML file each. The built-in ones
are in kind_definitions/ next to this module; more come as plugins,

- files: the folders SEQCARTO_KIND_DIRS names (separated as PATH is), each
  *.toml in them a kind -- one that puts existing pictures and analyses
  together differently needs no code;
- packages: an entry point in the group "seqcarto.kinds", giving a Kind, a
  dict as a file would hold, or a list of them (or a callable returning
  that) -- for a kind that brings its own analysis.

The list is read once, when this module is first imported. A plugin that
is broken or takes an id already given is left out with a warning; the
built-in ones must be right."""

from __future__ import annotations

import logging
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from importlib.metadata import entry_points
from pathlib import Path

log = logging.getLogger(__name__)
@dataclass(frozen=True)
class Unit:
    """Positions are whole numbers of `base`; `show` says how to write one."""

    base: str
    show: str  # "time" (12:05), "count" (Base 3.307), "fraction" (Umlauf 3,25: base is a thousandth)
    name: str = ""


@dataclass(frozen=True)
class Attribute:
    """Something a clip of this kind can be set to, under the clip's style."""

    id: str
    label: str
    options: tuple[tuple[str, str], ...] = ()
    """(value, label); none: a number."""


@dataclass(frozen=True)
class Kind:
    id: str
    name: str
    """The project's name to begin with."""
    one: str
    many: str
    icon: str
    """Material icon, while there is no spiral to show."""
    unit: Unit
    playback: str  # "video", "audio" or "none"
    shortest: int
    """The length (in its unit) a sequence of this kind has at least, as the
    spiral counts it: this short or shorter, it gets the fewest windings."""
    longest: int
    """... and at most: this long or longer, it gets the most windings."""
    clip_size: int
    """How high a clip is drawn to begin with, px: a film's frame shows at
    42, a page of music needs more."""
    min_clip: int
    """The shortest clip, in its unit: a fifth of a second of film, a codon."""
    attributes: tuple[Attribute, ...] = field(default=())
    step: int = 0
    """One step of the arrow keys while navigating, in its unit: a frame
    of film; 0 means the shortest clip."""


MINUTE = 60_000

# The spiral of a sequence: always the same circle, at least 5 and at most 20
# windings, in between by the length -- from the kind's shortest to its
# longest sequence (decided 2026-11-26, docs/konzept-sequenzarten.md).
FEWEST_TURNS, MOST_TURNS = 5, 20

BUILT_IN = Path(__file__).parent / "kind_definitions"
ENTRY_POINTS = "seqcarto.kinds"
ID = re.compile(r"[a-z][a-z0-9_]{1,31}")  # projects.kind is 32 characters
PLAYBACK = ("video", "audio", "none")
SHOW = ("time", "count", "fraction")


def kind_from(data: dict) -> Kind:
    """A kind from its description (a file's table); ValueError says what is wrong."""
    if not isinstance(data, dict):
        raise ValueError("a kind is a table")

    def text(table: dict, key: str, default: str | None = None) -> str:
        value = table.get(key, default)
        if not isinstance(value, str) or (default is None and not value):
            raise ValueError(f"{key} must be a text")
        return value

    def whole(key: str, least: int, default: int | None = None) -> int:
        value = data.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or value < least:
            raise ValueError(f"{key} must be a whole number of at least {least}")
        return value

    known = {"id", "order", "name", "one", "many", "icon", "playback", "shortest", "longest", "clip_size", "min_clip", "step", "unit", "attributes"}
    if unknown := sorted(set(data) - known):
        raise ValueError(f"unknown {', '.join(unknown)}")
    ident = text(data, "id")
    if not ID.fullmatch(ident):
        raise ValueError(f"id {ident!r}: small letters, digits and _, 2 to 32, a letter first")
    unit = data.get("unit")
    if not isinstance(unit, dict) or set(unit) - {"base", "show", "name"}:
        raise ValueError("unit must be a table of base, show and name")
    if text(unit, "show") not in SHOW:
        raise ValueError(f"unit.show must be one of {', '.join(SHOW)}")
    if text(data, "playback") not in PLAYBACK:
        raise ValueError(f"playback must be one of {', '.join(PLAYBACK)}")
    attributes = []
    for a in data.get("attributes", []):
        if not isinstance(a, dict) or set(a) - {"id", "label", "options"}:
            raise ValueError("an attribute is a table of id, label and options")
        options = a.get("options", [])
        if not isinstance(options, list) or not all(isinstance(o, list) and len(o) == 2 and all(isinstance(x, str) and x for x in o) for o in options):
            raise ValueError(f"attribute {a.get('id')!r}: options are [value, label] pairs")
        attributes.append(Attribute(text(a, "id"), text(a, "label"), tuple((v, label) for v, label in options)))
    kind = Kind(
        id=ident, name=text(data, "name"), one=text(data, "one"), many=text(data, "many"), icon=text(data, "icon", "folder") or "folder",
        unit=Unit(text(unit, "base"), unit["show"], text(unit, "name", "")), playback=data["playback"],
        shortest=whole("shortest", 1), longest=whole("longest", 2), clip_size=whole("clip_size", 6), min_clip=whole("min_clip", 1),
        attributes=tuple(attributes), step=whole("step", 0, 0),
    )
    if kind.longest <= kind.shortest:
        raise ValueError("longest must be more than shortest")
    if kind.clip_size > 144:
        raise ValueError("clip_size is at most 144 (what the editor lets one set)")
    return kind


def _read(path: Path) -> tuple[int, Kind]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    order = data.pop("order", 1000)
    if isinstance(order, bool) or not isinstance(order, int):
        raise ValueError("order must be a whole number")
    return order, kind_from(data)


def _plugins() -> list[tuple[str, int, Kind]]:
    """(where from, order, kind) of every plugin; the broken ones left out."""
    found: list[tuple[str, int, Kind]] = []
    for folder in filter(None, os.environ.get("SEQCARTO_KIND_DIRS", "").split(os.pathsep)):
        for path in sorted(Path(folder).glob("*.toml")):
            try:
                found.append((str(path), *_read(path)))
            except (OSError, ValueError, tomllib.TOMLDecodeError) as exc:
                log.warning("kind %s left out: %s", path, exc)
    for point in entry_points(group=ENTRY_POINTS):
        try:
            given = point.load()
            given = given() if callable(given) else given
            for item in given if isinstance(given, (list, tuple)) else [given]:
                if isinstance(item, Kind):
                    found.append((point.value, 1000, item))
                else:
                    item = dict(item)
                    order = item.pop("order", 1000)
                    found.append((point.value, order if isinstance(order, int) and not isinstance(order, bool) else 1000, kind_from(item)))
        except Exception as exc:  # noqa: BLE001 -- someone else's code: whatever it raises, it is left out
            log.warning("kinds of %s left out: %s", point.value, exc)
    return found


def load_kinds() -> tuple[Kind, ...]:
    """The built-in kinds, then the plugins', in their order."""
    built_in = [_read(path) for path in sorted(BUILT_IN.glob("*.toml"))]
    taken = {k.id for _, k in built_in}
    listed = [(order, 0, k) for order, k in built_in]
    for where, order, kind in _plugins():
        if kind.id in taken:
            log.warning("kind %s of %s left out: the id is taken", kind.id, where)
            continue
        taken.add(kind.id)
        listed.append((order, 1, kind))
    return tuple(k for _, _, k in sorted(listed, key=lambda x: (x[0], x[1], x[2].id)))


KINDS: tuple[Kind, ...] = load_kinds()
IDS = tuple(k.id for k in KINDS)
BY_ID = {k.id: k for k in KINDS}


def as_json() -> list[dict]:
    return [{**asdict(k), "step": k.step or k.min_clip} for k in KINDS]


def spiral_turns(kind: Kind, length: int) -> float:
    """How many windings a sequence's spiral has: 5 to 20 by its length,
    filling the circle; one shorter than the kind's shortest ends early,
    the windings as far apart as with 5, and the middle stays empty."""
    if length < kind.shortest:
        return max(0.05, FEWEST_TURNS * length / kind.shortest)
    span = max(1, kind.longest - kind.shortest)
    share = min(1.0, max(0.0, (length - kind.shortest) / span))
    return FEWEST_TURNS + (MOST_TURNS - FEWEST_TURNS) * share
