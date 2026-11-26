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
    clip_size: int
    """How high a clip is drawn to begin with, px: a film's frame shows at
    42, a page of music needs more."""
    min_clip: int
    """The shortest clip, in its unit: a fifth of a second of film, a codon."""
    attributes: tuple[Attribute, ...] = field(default=())


TIME = Unit("ms", "time")
KINDS: tuple[Kind, ...] = (
    Kind("movie", "Movie", "Film", "Filme", "movie", TIME, "video", 10 * 60_000, 42, 200,
         (Attribute("clipView", "Ansicht", (("om", "OM-Image"), ("motion", "Motion"), ("sonogram", "Sonogramm"))), Attribute("clipSize", "Größe"))),
    Kind("music", "Music", "Musikstück", "Musikstücke", "music_note", TIME, "audio", 2 * 60_000, 140, 200,
         # the ids are the bands of the pictures and their options (tools/werkstatt music.py)
         (Attribute("noten", "Noten", (("noten", "Noten und Stimmen"), ("stimmen", "Nur Stimmlinien"), ("klang", "Klangbild"))),
          Attribute("harmonie", "Harmonie", (("kreis", "Quintenkreis mit Tonart"), ("uhr", "Rhythmus-Uhr je Takt"))))),
    Kind("genetics", "Genetics", "Genom", "Genome", "biotech", Unit("base", "count", "Base"), "none", 3000, 110, 3),
    Kind("ecg", "ECG", "Aufzeichnung", "Aufzeichnungen", "monitor_heart", TIME, "none", 5 * 60_000, 100, 200),
    Kind("gravitational_wave", "Gravitational Waves", "Gravitationswelle", "Gravitationswellen", "waves", TIME, "audio", 10_000, 110, 20),
    Kind("star", "Stars and Planets", "Lichtkurve", "Lichtkurven", "public", Unit("milliturn", "fraction", "Umlauf"), "none", 10_000, 100, 10),
    Kind("particles", "Particles", "Datensatz", "Datensätze", "hub", Unit("event", "count", "Ereignis"), "none", 10_000, 110, 1),
)
IDS = tuple(k.id for k in KINDS)
BY_ID = {k.id: k for k in KINDS}


def as_json() -> list[dict]:
    return [asdict(k) for k in KINDS]
