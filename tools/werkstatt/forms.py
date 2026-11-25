"""What has been written about the form of the pieces, and where that is in
the recording.

Only sections whose bars a score or the literature gives. They count bars,
the recording has seconds: barlines.py finds where every bar is.
"""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

# Per recording: where it is from; the bars as (how many, beats in each);
# [(bar, [(heading style, title)])]; known places {bar: s} where the metre
# changes. Bars are counted in the scans (data/sequenzen/*/noten, pages.py),
# the tens printed in the Moldau agree.
FORMS = {
    "moldau": [("Partitur Eulenburg (IMSLP 48503); Titel der Abschnitte aus der Partitur, Form nach Wikipedia", [(117, 2), (63, 2), (58, 4), (189, 2)], [
        (1, [("Einleitung", "Die Quellen der Moldau")]), (36, [("Thema A", "Moldau")]), (80, [("Episode", "Waldjagd")]), (118, [("Episode", "Bauernhochzeit")]),
        (181, [("Episode", "Mondschein, Nymphenreigen")]), (239, [("Reprise", "Tempo I"), ("Thema A", "Moldau")]), (271, [("Episode", "St.-Johann-Stromschnellen")]),
        (333, [("Thema A", "Più moto: Die Moldau strömt breit dahin")]), (359, [("Coda", "Vyšehrad-Motiv")])], {118: 233.0, 181: 326.0, 239: 490.0})],
    "bergkoenig": [("Partitur Peters (IMSLP 912194), Buchstaben und Tempi", [(88, 4)], [
        (1, [("Einleitung", "Fermate")]), (2, [("Thema A", "Fagotte, Celli und Bässe gezupft")]), (26, [("Thema A", "Buchstabe A")]), (50, [("Thema A", "Buchstabe B: Più vivo")]),
        (66, [("Überleitung", "Buchstabe C: stringendo al fine")]), (74, [("Coda", "Buchstabe D")])], {})],
    "morgenstimmung": [("Partitur Peters (IMSLP 912194), Buchstaben und Tempi", [(87, 2)], [
        (1, [("Thema A", "Flöte und Oboe im Wechsel")]), (21, [("Thema A", "Buchstabe A: alle, forte")]), (30, [("Überleitung", "Buchstabe B")]), (38, [("Überleitung", "Buchstabe C")]),
        (46, [("Überleitung", "Buchstabe D")]), (50, [("Episode", "Horn solo")]), (56, [("Thema A", "Buchstabe E: Oboe und Fagott")]), (64, [("Zwischenspiel", "tranquillo")]),
        (77, [("Coda", "Buchstabe F")])], {})],
    "fruehling": [("Partitur Eulenburg (IMSLP 922147), mit den Zeilen des Sonetts; Ritornelle nach teoria.com", [(82, 4)], [
        (1, [("Ritornell", "A: Giunt' è la Primavera")]), (13, [("Episode", "B: Il canto de gl' Uccelli")]), (27, [("Ritornell", "2")]), (31, [("Episode", "C: E i fonti …")]),
        (40, [("Ritornell", "3")]), (44, [("Episode", "D: Tuoni")]), (55, [("Ritornell", "4")]), (59, [("Episode", "E: Canto d' Uccelli")]),
        (66, [("Ritornell", "5")]), (70, [("Episode", "Soli und Schlussritornell")])], {}),
        ("Partitur Eulenburg (IMSLP 922147)", [(40, 3)], [], {}),
        ("Partitur Eulenburg (IMSLP 922147); Ritornelle nach teoria.com", [(89, 4)], [
            (1, [("Ritornell", "1")]), (12, [("Episode", "Solo 1")]), (22, [("Ritornell", "2")]), (34, [("Episode", "Solo 2")]),
            (58, [("Ritornell", "3")]), (71, [("Episode", "Solo 3")]), (79, [("Ritornell", "Schluss")])], {})],
    "musik": ["hauptstimme"] * 4,
}
# the large parts of the Eroica (Wikipedia, "Symphony No. 3"); the themes and
# who plays them come from Hauptstimme (Gotham et al., CC BY-SA)
EROICA = [{1: "Exposition", 154: "Durchführung"}, {1: "Exposition", 69: "Trio", 105: "Reprise", 114: "Durchführung", 173: "Reprise", 209: "Coda"},
          {1: "Exposition", 171: "Trio", 266: "Reprise"}, {381: "Reprise", 431: "Coda"}]
PARTS = {"Fl": "Flöte", "Ob": "Oboe", "Cl": "Klarinette", "Bsn": "Fagott", "Hn": "Horn", "Tpt": "Trompete", "Timp": "Pauke", "Vln": "Geige", "Vla": "Bratsche", "Vc": "Cello", "Cb": "Kontrabass"}


def hauptstimme(folder: Path, movement: int, duration: float, bpm: float):
    """Bars as played (number per bar, beats in each), headings, and who has
    the melody from which bar (and beat) on."""
    rows = list(csv.DictReader(open(folder / f"Beethoven_Op.55_{movement}.csv")))
    expanded, last = [], None
    for r in rows:
        m, beat = int(r["measure"]), float(r["beat"])
        if m != last:
            expanded.append(m)
            last = m
    # with all repeats, or with none: what fits the tempo heard
    straight = []
    for m in expanded:
        if not straight or m > max(straight):
            straight.append(m)
    beats = {1: 3, 2: 2, 3: 3, 4: 2}[movement]
    fit = lambda b: abs(np.log2(len(b) * beats * 60 / duration / bpm)) % 1
    near = lambda b: min(fit(b), 1 - fit(b))
    bars = min((expanded, straight), key=near)
    notes = list(csv.DictReader(open(folder / f"Beethoven_Op.55_{movement}_annotations.csv")))
    heads = {}
    first = {m: i for i, m in reversed(list(enumerate(bars)))}
    run = None
    for n, r in enumerate(notes):
        letter = r["label"].strip("'")[:1].upper()
        if letter != run:
            after = [int(x["measure"]) for x in notes[n + 1:] if x["label"].strip("'")[:1].upper() != letter]
            if not after or after[0] - int(r["measure"]) >= 6:  # not every aside
                heads.setdefault(int(r["measure"]), []).append((f"Thema {letter}" if letter in "ABCDEFGH" else "Variation", r["label"]))
            run = letter
    for m, style in EROICA[movement - 1].items():
        heads.setdefault(m, []).insert(0, (style, ""))
    headings = [(first[min(first, key=lambda x: abs(x - m))] + 1, h) for m, h in sorted(heads.items())]
    leads = [(first[min(first, key=lambda x: abs(x - int(r["measure"])))] + 1, float(r["measure_fraction"]), PARTS.get(r["instrument"], r["instrument"]), r["label"]) for r in notes]
    return bars, beats, headings, sorted(leads)


# the key a source gives, where it is another than the one heard most of the time
HOME = {"moldau": "e-Moll", "steppe": "a-Moll"}
# what a source says without saying where
ORDER = {
    "rondo": "Reihenfolge laut Wikipedia („Schubert's last sonatas“): A B A, Durchführung, A B A, Coda. Die Stellen nennt die Quelle nicht.",
    "steppe": "Laut Wikipedia: erst das russische Lied (Klarinette, Horn), dann die orientalische Weise (Englischhorn), dazwischen das Getrappel (gezupft); beide zusammen; am Ende nur das russische. Die Stellen nennt die Quelle nicht.",
}
