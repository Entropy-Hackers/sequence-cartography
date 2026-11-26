"""The kinds of sequence there are -- the one list API, web (via GET
/api/kinds) and workers read (docs/konzept-sequenzarten.md). Static for now;
plugins and kinds made in the app come later, when they are needed."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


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
    per_turn: int
    """How much of it goes on one winding of the spiral, in its unit."""
    attributes: tuple[Attribute, ...] = field(default=())


TIME = Unit("ms", "time")
KINDS: tuple[Kind, ...] = (
    Kind("movie", "Movie", "Film", "Filme", "movie", TIME, "video", 10 * 60_000,
         (Attribute("clipView", "Ansicht", (("om", "OM-Image"), ("motion", "Motion"), ("sonogram", "Sonogramm"))), Attribute("clipSize", "Größe"))),
    Kind("music", "Music", "Musikstück", "Musikstücke", "music_note", TIME, "audio", 2 * 60_000),
    Kind("genetics", "Genetics", "Genom", "Genome", "biotech", Unit("base", "count", "Base"), "none", 3000),
    Kind("ecg", "ECG", "Aufzeichnung", "Aufzeichnungen", "monitor_heart", TIME, "none", 5 * 60_000),
    Kind("gravitational_wave", "Gravitational Waves", "Gravitationswelle", "Gravitationswellen", "waves", TIME, "audio", 10_000),
    Kind("star", "Stars and Planets", "Lichtkurve", "Lichtkurven", "public", Unit("milliturn", "fraction", "Umlauf"), "none", 10_000),
    Kind("particles", "Particles", "Datensatz", "Datensätze", "hub", Unit("event", "count", "Ereignis"), "none", 10_000),
)
IDS = tuple(k.id for k in KINDS)
BY_ID = {k.id: k for k in KINDS}


def as_json() -> list[dict]:
    return [asdict(k) for k in KINDS]
