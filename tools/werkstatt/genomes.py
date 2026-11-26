"""Genomes as text: a word is a gene (or what one is cut into), divided
between codons. Reads GenBank files; which and what they are called is in
GENOMES."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from pictures import BASES, KIND_COLOR, MUTED, fit, genome_word, genetic_code, rgb, spiral_of

KIND_NAME = {"CDS": "Protein-Gen", "rRNA": "rRNA", "tRNA": "tRNA", "D-loop": "Kontrollregion", "zwischen": "zwischen Genen"}
ORDER = list(KIND_NAME)
GAP = 100  # bases between genes that make a word of their own
SHORT = 30  # what is left of a gene under another one, at least

MITO = {"ND1": "Komplex I: ND1, ND2", "COX1": "Komplex IV und V: COX und ATP", "ND3": "Komplex I: ND3 bis ND6", "CYTB": "Komplex III: CYTB"}
GENOMES = {
    "genom": ("Mitochondrien-DNA des Menschen", "Mensch, Mitochondrium", ["genom/roh/mensch-mitochondrium-NC_012920.gb"], MITO, "Die tRNAs stehen wie Satzzeichen zwischen den Genen."),
    "neandertaler": ("Mitochondrien-DNA eines Neandertalers", "Neandertaler", ["neandertaler/roh/NC_011137.gb"], MITO, "Aus einem rund 38 000 Jahre alten Knochen (Vindija). Dieselbe Ordnung der Gene wie beim heutigen Menschen."),
    "schimpanse": ("Mitochondrien-DNA des Schimpansen", "Schimpanse", ["schimpanse/roh/NC_001643.gb"], MITO, "Dieselbe Ordnung der Gene wie beim Menschen."),
    "maus": ("Mitochondrien-DNA der Maus", "Maus", ["maus/roh/NC_005089.gb"], MITO, "Dieselbe Ordnung der Gene wie beim Menschen."),
    "phix174": ("Bakteriophage ΦX174", "ΦX174", ["phix174/roh/NC_001422.gb"], {}, "Das erste vollständig gelesene DNA-Genom (Sanger 1977). Gene liegen hier übereinander."),
    "lambda": ("Bakteriophage λ", "Phage λ", ["lambda/roh/NC_001416.gb"],
               {"Z": "Schwanz", "lom": "Nebenregion", "int": "Einbau und Rekombination", "N": "Umschalter: cI und cro", "O": "Verdopplung", "Q": "Späte Gene und Auflösung"}, "Kopf, Schwanz, Schalter: die Gene stehen in der Reihenfolge ihrer Aufgaben."),
    "sars-cov-2": ("SARS-CoV-2", "SARS-CoV-2", ["sars-cov-2/roh/NC_045512.gb"], {"S": "Spike", "ORF3a": "Hülle und Zusatzgene", "N": "Nukleokapsid"}, "Das lange erste Gen wird nach dem Übersetzen in 16 Teile geschnitten; jedes ist hier ein Wort."),
    "hiv-1": ("HIV-1", "HIV-1", ["hiv-1/roh/NC_001802.gb"], {"vif": "Zusatzgene", "env": "Hülle", "nef": "Ende"}, "gag und pol werden nach dem Übersetzen in ihre Teile geschnitten."),
    "hepatitis-b": ("Hepatitis-B-Virus", "Hepatitis B", ["hepatitis-b/roh/NC_003977.gb"], {}, "Eines der kleinsten Genome: fast jede Base gehört zu zwei Genen."),
    "ebola": ("Ebolavirus", "Ebola", ["ebola/roh/NC_002549.gb"], {"GP": "Oberfläche und Zusatzgene", "L": "Polymerase"}, "Gegenläufige RNA; gezeigt ist die lesbare Gegenkopie."),
    "influenza": ("Grippevirus A, Puerto Rico 1934", "Influenza A", [f"influenza/roh/NC_0020{n}.gb" for n in (23, 21, 22, 17, 19, 18, 16, 20)], {}, "Acht getrennte Stücke RNA; jedes ist ein Kapitel."),
    "chloroplast": ("Chloroplast der Acker-Schmalwand", "Chloroplast", ["chloroplast/roh/NC_000932.gb"], {}, "Zwei große Abschnitte sind gegenläufig gleich (umgekehrte Wiederholung)."),
}


def parse(path: Path):
    """The bases, and the features as (start, end, kind, reversed, gene,
    product, (coding start, coding end) or None)."""
    head, origin = path.read_text().split("ORIGIN", 1)
    seq = re.sub(r"[^a-z]", "", origin.split("//")[0]).upper().replace("U", "T")
    table = re.search(r"/transl_table=(\d+)", head)
    feats, peptides = [], []
    for part in re.split(r"\n     (?=\S)", head.split("FEATURES", 1)[1]):
        m = re.match(r"(tRNA|rRNA|CDS|D-loop|mat_peptide)\s+(.+?)(?=\n\s+/|\Z)", part, re.S)
        if not m:
            continue
        kind, where = m[1], re.sub(r"\s", "", m[2])
        rev = "complement" in where
        if "," not in where and ".." not in where:
            continue
        spans = [(int(a) - 1, int(b)) for a, b in re.findall(r"[<>]?(\d+)\.\.[<>]?(\d+)", where)]
        q = {k: re.sub(r"\s+", " ", v) for k, v in re.findall(r'/(gene|product|note|locus_tag)="([^"]+)"', part)}
        gene = q.get("gene") or short(q.get("product", "")) or q.get("locus_tag", "")
        shift = int(x[1]) - 1 if (x := re.search(r"/codon_start=(\d)", part)) else 0
        if kind in ("CDS", "mat_peptide"):
            done = -shift
            out = []
            for a, b in (sorted(spans, reverse=True) if rev and len(spans) > 1 and spans[0][0] < spans[-1][0] else spans):
                lead = -done % 3
                out.append((a, b, "CDS", rev, gene if kind == "CDS" else short(q.get("product", gene)), q.get("product", ""), (a, b - lead) if rev else (a + lead, b), gene))
                done += b - a
            (peptides if kind == "mat_peptide" else feats).append(out)
        else:
            feats.append([(a, b, kind, False if kind == "D-loop" else rev, gene, q.get("product", ""), None, gene) for a, b in spans])
    # a protein that is cut up afterwards shows as its pieces, the smallest
    def within(p, out):
        return p is not out and all(any(a >= oa and b <= ob for oa, ob, *_ in out) for a, b, *_ in p)

    peptides = [p for p in peptides if sum(within(q, p) for q in peptides) < 2]
    cut = []
    for out in feats:
        if out[0][2] == "CDS" and peptides:
            size = sum(b - a for a, b, *_ in out)
            inside = [p for p in peptides if within(p, out)]
            if inside and sum(b - a for p in inside for a, b, *_ in p) > .6 * size:
                continue
        cut.append(out)
    return seq, [f for out in cut + [p for p in peptides] for f in out], int(table[1]) if table else 1


def short(product: str) -> str:
    """A label that fits over a word."""
    p = re.sub(r"\s*(protein|polypeptide)$", "", product)
    p = p if len(p) <= 18 else p.split(",")[0].split(" (")[0]
    while len(p) > 22 and " " in p:
        p = p.rsplit(" ", 1)[0]
    return p


def laid_out(feats, n):
    """Side by side, each with what lies under it: (start, end, feature or
    None, names hidden)."""
    out, end = [], 0
    for f in sorted(dict.fromkeys(feats), key=lambda f: (f[0], -(f[1]))):
        s = max(f[0], end)
        if f[1] - s < SHORT and f[1] - f[0] >= SHORT or f[1] <= s:
            if out and out[-1][2]:
                out[-1][3].append(f[4] or f[5])
            continue
        if s - end >= GAP:
            out.append([end, s, None, []])
        elif out:
            out[-1][1] = s
        else:
            s = 0
        out.append([s, f[1], f, []])
        end = f[1]
    if n - end >= GAP:
        out.append([end, n, None, []])
    elif out:
        out[-1][1] = n
    return out


def inverted_repeat(seq):
    """The big inverted repeat of a chloroplast: (start, end) of both."""
    comp = str.maketrans("ACGT", "TGCA")
    n, k = len(seq), 60
    back = seq.translate(comp)[::-1]
    where = {back[i:i + k]: i for i in range(0, n - k)}
    best = (0, 0, 0)
    i = 0
    while i < n - k:
        j = where.get(seq[i:i + k])
        if j is None:
            i += 20
            continue
        a, b = i, j
        while a and b and seq[a - 1] == back[b - 1]:
            a, b = a - 1, b - 1
        e, f = i, j
        while e < n and f < n and seq[e] == back[f]:
            e, f = e + 1, f + 1
        if e - a > best[2] - best[0] if best[2] else True:
            best = (a, b, e)
        i = e + 1
    a, b, e = best
    return (a, e), (n - (b + e - a), n - b)


def genome(ident: str, data: Path, out: Path, Work, hexa):
    title, label, files, chapters, remark = GENOMES[ident]
    pieces = [parse(data / f) for f in files]
    total = sum(len(p[0]) for p in pieces)
    accession = ", ".join(Path(f).stem.split("-")[-1] for f in files)
    if len(files) > 2:
        accession = Path(files[0]).stem + " und weitere"
    work = Work(out, ident, title=title, short=label, group="genom", icon="biotech", unit="Base", height=118, length=total,
                subtitle=f"Vollständig, {f'{total:,}'.replace(',', ' ')} Basen (NCBI {accession}). " + remark)
    work.m["legend"] = [["Wort", "Ein Gen. Trennstelle: alle 90 Basen = 30 Codons, nie mitten im Codon. Liegt ein anderes Gen darunter, steht es im Hinweis zum Wort."],
                        ["Schlüsselbild", "Protein-Gene: oben wasserabweisend (dunkel), unten wasserliebend (hell). Ein hoher dunkler Hügel ist meist ein Stück, das durch die Membran geht. Großer Buchstabe: die Aminosäure, die diese tRNA bringt. Sonst: G gegen C aufsummiert."],
                        ["Kleine Bilder", "„Chaos-Game“-Punktbild der Basenfolge je Spalte."],
                        ["Streifen", "Eine Pixelspalte je Base, darunter der GC-Anteil."],
                        ["Pfeil ←", "Vom Gegenstrang gelesen."]]
    used, kinds, letters, begun = set(), np.zeros(total, int), [], []
    offset = 0
    for piece, (seq, feats, table) in enumerate(pieces):
        genetic_code(table)
        words = laid_out(feats, len(seq))
        regions = []
        if ident == "chloroplast":
            (a, b), (c, d) = sorted(inverted_repeat(seq))
            regions = [(0, "Großer Einzelabschnitt"), (a, "Wiederholung B"), (b, "Kleiner Einzelabschnitt"), (c, "Wiederholung A")]
        since = 0
        for i, (s, e, f, hidden) in enumerate(words):
            kind = f[2] if f else "zwischen"
            gene, product, rev, whole = (f[4], f[5], f[3], f[7]) if f else ("", "", False, "")
            used.add(kind)
            kinds[offset + s:offset + e] = ORDER.index(kind)
            name = None
            if len(pieces) > 1:
                name = f"Stück {piece + 1}: {whole}" if i == 0 or (i == 1 and not words[0][2]) and not begun_at(begun, offset) else None
            elif regions and s >= regions[0][0]:
                name = regions.pop(0)[1]
            elif i == 0:
                name = {"genom": "Kontrollregion", "maus": "Ribosomale RNA", "neandertaler": "Kontrollregion", "schimpanse": "Ribosomale RNA", "lambda": "Kopf", "sars-cov-2": "Kopiermaschine", "hiv-1": "gag und pol", "ebola": "Innenteile"}.get(ident, "Das ganze Genom")
            elif kind == "CDS" and whole in chapters and chapters[whole] not in [t for _, t in begun]:
                name = chapters[whole]
            elif kind == "rRNA" and chapters is MITO and "Ribosomale RNA" not in [t for _, t in begun]:
                name = "Ribosomale RNA"
            elif kind == "D-loop" and chapters is MITO and i:
                name = "Kontrollregion (Ende)" if ident in ("genom", "neandertaler") else "Kontrollregion"
            if name:
                begun.append((offset + s, name))
                work.paragraph(offset + s)
                since = 0
            elif since >= 10 and kind != "tRNA":
                work.paragraph(offset + s)
                since = 0
            since += 1
            picture = genome_word(seq, s, e, kind, rev, gene, product, KIND_COLOR[ORDER.index(kind)], f[6] if f else None)
            info = [KIND_NAME[kind], product if product != gene else "", "Gegenstrang" if rev and kind != "D-loop" else "", "darunter: " + ", ".join(dict.fromkeys(hidden)) if hidden else ""]
            work.word(offset + s, offset + e, picture, "Kontrollregion" if kind == "D-loop" else gene, ", ".join(x for x in info if x))
        letters.append(seq)
        offset += len(seq)
    for (s, name), nxt in zip(begun, [*begun[1:], (total, "")]):
        work.chapter(name, s, nxt[0])
    work.m["key"] = [[hexa(KIND_COLOR[ORDER.index(k)]), KIND_NAME[k]] for k in ORDER if k in used] + [[hexa(c), f"Base {b}"] for b, c in BASES.items()]
    strip = np.empty((56, total, 3))
    strip[:22] = np.array(KIND_COLOR)[kinds][None]
    strip[22:] = np.array([BASES.get(b, MUTED) for b in "".join(letters)])[None]
    work.spiral("folge", "Ganzes Molekül" if len(files) == 1 else "Alle acht Stücke", "equal", spiral_of(fit(strip, 10000, 56)))
    return work.done()


def begun_at(begun, offset):
    return any(at >= offset for at, _ in begun)
