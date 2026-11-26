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


TIME = Unit("ms", "time")
MINUTE = 60_000

# The spiral of a sequence: always the same circle, at least 5 and at most 20
# windings, in between by the length -- from the kind's shortest to its
# longest sequence (decided 2026-11-26, docs/konzept-sequenzarten.md).
FEWEST_TURNS, MOST_TURNS = 5, 20
KINDS: tuple[Kind, ...] = (
    Kind("movie", "Movie", "Film", "Filme", "movie", TIME, "video", MINUTE, 180 * MINUTE, 42, 200,
         (Attribute("clipView", "Ansicht", (("om", "OM-Image"), ("motion", "Motion"), ("sonogram", "Sonogramm"))), Attribute("clipSize", "Größe")),
         step=40),  # a frame at 25 per second
    Kind("music", "Music", "Musikstück", "Musikstücke", "music_note", TIME, "audio", MINUTE, 90 * MINUTE, 140, 200,
         # the ids are the bands of the pictures and their options (tools/werkstatt music.py)
         (Attribute("noten", "Noten", (("noten", "Noten und Stimmen"), ("stimmen", "Nur Stimmlinien"), ("klang", "Klangbild"))),
          Attribute("harmonie", "Harmonie", (("kreis", "Quintenkreis mit Tonart"), ("uhr", "Rhythmus-Uhr je Takt"))))),
    Kind("genetics", "Genetics", "Genom", "Genome", "biotech", Unit("base", "count", "Base"), "none", 1000, 200_000, 110, 3),
    Kind("ecg", "ECG", "Aufzeichnung", "Aufzeichnungen", "monitor_heart", TIME, "none", MINUTE, 60 * MINUTE, 100, 200),
    Kind("gravitational_wave", "Gravitational Waves", "Gravitationswelle", "Gravitationswellen", "waves", TIME, "audio", 1000, 64_000, 110, 20),
    Kind("star", "Stars and Planets", "Lichtkurve", "Lichtkurven", "public", Unit("milliturn", "fraction", "Umlauf"), "none", 10_000, 1_000_000, 100, 10),
    Kind("particles", "Particles", "Datensatz", "Datensätze", "hub", Unit("event", "count", "Ereignis"), "none", 100, 100_000, 110, 1),
)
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
