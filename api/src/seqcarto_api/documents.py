"""Making documents from raw sequences, and the pictures their clips need
(docs/konzept-rohsequenzen.md)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from seqcarto_core import Clip, clips
from seqcarto_core.kinds import BY_ID
from sqlalchemy import select

from .models import (
    AnalysisRun,
    AnalysisStatus,
    DerivativeKind,
    ParagraphStyle,
    Placement,
    Sequence,
    SequenceRevision,
    SourceAsset,
    SourceDerivative,
    StructureTag,
    Suggestion,
)

# Seeded onto every new sequence (create_document) so the format editor
# never starts empty: character styles for the heading scale, body text
# and three clip sizes, and paragraph styles of the same names, each
# linked to its character style (so "H1" as a paragraph brings its bold
# 26 pt text along, like a word processor's heading).
DEFAULT_CHARACTER_STYLES = (
    ("Title", {"size": 32, "bold": True}),
    ("H1", {"size": 26, "bold": True}),
    ("H2", {"size": 22, "bold": True}),
    ("H3", {"size": 19, "bold": True}),
    ("H4", {"size": 16, "bold": True}),
    ("Text", {"size": 16}),
    ("Clip", {"clipView": "om", "clipSize": 42}),
    ("Clip klein", {"clipView": "om", "clipSize": 24}),
    ("Clip groß", {"clipView": "om", "clipSize": 78}),
)
DEFAULT_PARAGRAPH_STYLES = (
    ("Title", {"spaceBefore": 0, "spaceAfter": 18}),
    ("H1", {"spaceBefore": 18, "spaceAfter": 9, "outlineLevel": 1}),
    ("H2", {"spaceBefore": 15, "spaceAfter": 6, "outlineLevel": 2}),
    ("H3", {"spaceBefore": 12, "spaceAfter": 6, "outlineLevel": 3}),
    ("H4", {"spaceBefore": 9, "spaceAfter": 3, "outlineLevel": 4}),
    ("Text", {"spaceAfter": 15}),
)


def seed_default_styles(session, sequence: Sequence, clip_size: int = 42) -> dict[tuple[str, str], ParagraphStyle]:
    """(target, name) -> style. `clip_size`: its kind's clip height; the
    three clip styles are made in proportion to it."""
    styles = {}
    for name, attributes in DEFAULT_CHARACTER_STYLES:
        attributes = dict(attributes)
        if "clipSize" in attributes:
            attributes["clipSize"] = round(attributes["clipSize"] * clip_size / 42)
        styles["character", name] = ParagraphStyle(sequence_id=sequence.id, target="character", name=name, attributes=attributes)
    session.add_all(styles.values())
    session.flush()
    for name, attributes in DEFAULT_PARAGRAPH_STYLES:
        character = styles.get(("character", name))
        linked = {**attributes, "charStyleId": str(character.id)} if character else dict(attributes)
        styles["paragraph", name] = ParagraphStyle(sequence_id=sequence.id, target="paragraph", name=name, attributes=linked)
    session.add_all(styles.values())
    session.flush()
    return styles


def automatic_cuts(session, source: SourceAsset) -> list[int]:
    """Where the automatic analysis cuts the film -- the latest finished
    one, whatever documents made of it since."""
    run = session.scalar(
        select(AnalysisRun.id)
        .where(AnalysisRun.source_id == source.id, AnalysisRun.kind == "video_analysis", AnalysisRun.status == AnalysisStatus.READY)
        .order_by(AnalysisRun.created_at.desc())
        .limit(1)
    )
    if run is not None:
        found = session.scalars(select(Suggestion.position).where(Suggestion.analysis_run_id == run, Suggestion.kind == "cut_candidate"))
    else:
        # analysed elsewhere (a copied row): its clips' pictures say where
        found = (
            d.extra["start_ms"]
            for d in source.derivatives
            if d.kind == DerivativeKind.OM_TILE and not d.extra.get("on_demand")
        )
    return sorted({c for c in found if 0 < c < (source.length or 0)})


def free_title(session, project_id: uuid.UUID, filename: str) -> str:
    """"film.mp4" -> "film", or "film 2" if the project has one already."""
    base = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", filename).strip()[:240] or filename[:240]
    taken = {t.lower() for t in session.scalars(select(Sequence.title).where(Sequence.project_id == project_id))}
    title, n = base, 2
    while title.lower() in taken:
        title, n = f"{base} {n}", n + 1
    return title


def create_document(
    session, source: SourceAsset, title: str, *, cuts: list[int] | None = None, title_paragraph: bool = False,
    paragraphs: list[tuple[int, str, str | None]] = (),
) -> Sequence:
    """The whole raw sequence as one placement, cut where the automatic
    analysis cuts it. `paragraphs`: where the analysis proposes them, as
    (position, text, paragraph style or None) -- a chapter as a heading,
    a stretch of a recording as plain text; in order."""
    sequence = Sequence(project_id=source.project_id, title=title, profile=source.profile, hierarchy_profile={})
    session.add(sequence)
    session.flush()
    styles = seed_default_styles(session, sequence, BY_ID[source.kind].clip_size if source.kind in BY_ID else 42)
    revision = SequenceRevision(sequence_id=sequence.id)
    session.add(revision)
    session.flush()
    session.add(Placement(
        revision_id=revision.id, order_index=0, source_id=source.id, source_start=0, source_end=source.length,
        cuts=automatic_cuts(session, source) if cuts is None else cuts,
    ))
    # Every sequence starts with one real paragraph at position 0 -- without
    # it, the leading stretch of clips has no tag at all, so the editor
    # groups it without a heading tag and renders no editable title there
    # (found live: "ich kann den Text ganz am Anfang nicht editieren").
    # Blank and un-styled, same as any Return-created paragraph.
    if title_paragraph:
        session.add(StructureTag(
            revision_id=revision.id, at=0, ordinal=0, level=1, title=title, origin="manual", style_id=styles["paragraph", "Title"].id,
        ))
    ordinal = {0: 1 if title_paragraph else 0}
    if not paragraphs or paragraphs[0][0] != 0:
        session.add(StructureTag(revision_id=revision.id, at=0, ordinal=ordinal[0], level=1, title="", origin="manual"))
        ordinal[0] += 1
    for at, text, style in paragraphs:
        n = ordinal.get(at, 0)
        ordinal[at] = n + 1
        style_id = styles["paragraph", style].id if style else None
        session.add(StructureTag(revision_id=revision.id, at=at, ordinal=n, level=1, title=text, origin="analysis", style_id=style_id))
    sequence.current_revision_id = revision.id
    session.flush()
    return sequence


# ---- the clips' pictures ----


def clips_of(revision: SequenceRevision) -> list[Clip]:
    return clips([p.to_core() for p in revision.placements])


def missing_pictures(session, revision: SequenceRevision) -> dict[uuid.UUID, list[tuple[int, int]]]:
    """source id -> the ranges shown as clips that have no picture yet."""
    wanted: dict[uuid.UUID, set] = {}
    for clip in clips_of(revision):
        wanted.setdefault(uuid.UUID(clip.source), set()).add((clip.source_start, clip.source_end))
    there: dict[uuid.UUID, set] = {}
    for source_id, extra in session.execute(
        select(SourceDerivative.source_id, SourceDerivative.extra).where(
            SourceDerivative.source_id.in_(list(wanted)), SourceDerivative.kind == DerivativeKind.OM_TILE
        )
    ):
        if not extra.get("variant"):  # drawn with other choices than the first: not the clip's own picture
            there.setdefault(source_id, set()).add((extra.get("start_ms"), extra.get("end_ms")))
    missing = {s: sorted(ranges - there.get(s, set())) for s, ranges in wanted.items()}
    return {s: ranges for s, ranges in missing.items() if ranges}


# A run that never came to an end (a worker gone away) must not block for good.
RENDER_PATIENCE = timedelta(minutes=10)


def order_pictures(session, revision: SequenceRevision) -> tuple[list[AnalysisRun], list[AnalysisRun]]:
    """(runs to wait for, of these the new ones to enqueue after the commit)."""
    waiting_for, new = [], []
    since = datetime.now(timezone.utc) - RENDER_PATIENCE
    for source_id, ranges in missing_pictures(session, revision).items():
        under_way = session.scalars(
            select(AnalysisRun).where(
                AnalysisRun.source_id == source_id,
                AnalysisRun.kind == "clip_render",
                AnalysisRun.status.in_((AnalysisStatus.WAITING, AnalysisStatus.RUNNING)),
                AnalysisRun.created_at > since,
            )
        ).all()
        left = {tuple(r) for r in ranges}
        for run in under_way:
            ordered = {tuple(r) for r in run.params.get("ranges", [])}
            if ordered & left:
                waiting_for.append(run)
                left -= ordered
        if left:
            run = AnalysisRun(source_id=source_id, kind="clip_render", params={"ranges": sorted(map(list, left))}, status=AnalysisStatus.WAITING)
            session.add(run)
            new.append(run)
            waiting_for.append(run)
    session.flush()
    return waiting_for, new


def order_variants(session, revision: SequenceRevision, wanted: list[tuple[int, int, str, uuid.UUID | None]]) -> list[AnalysisRun]:
    """Pictures of clips drawn with other choices than their kind's first
    (docs/konzept-sequenzarten.md: a clip's attributes), (source start,
    source end, variant, raw sequence or None for any that shows the
    range) -- only of ranges the document shows and of raw sequences of
    another kind than film. Returns the new runs."""
    shown: dict[uuid.UUID, set] = {}
    for clip in clips_of(revision):
        shown.setdefault(uuid.UUID(clip.source), set()).add((clip.source_start, clip.source_end))
    new = []
    for source_id, ranges in shown.items():
        source = session.get(SourceAsset, source_id)
        if source is None or source.kind == "movie":
            continue
        there = {(d.extra.get("start_ms"), d.extra.get("end_ms"), d.extra.get("variant")) for d in source.derivatives if d.kind == DerivativeKind.OM_TILE}
        left = sorted({(a, b, v) for a, b, v, of in wanted if of in (None, source_id) and (a, b) in ranges and v and (a, b, v) not in there})
        if left:
            run = AnalysisRun(source_id=source_id, kind="clip_render", params={"ranges": [], "variants": [list(x) for x in left]}, status=AnalysisStatus.WAITING)
            session.add(run)
            new.append(run)
    session.flush()
    return new


# ---- what is used ----


def used_ranges(session, source_ids) -> dict[uuid.UUID, list[tuple[int, int]]]:
    """source id -> the parts of it documents show today, merged."""
    rows = session.execute(
        select(Placement.source_id, Placement.source_start, Placement.source_end)
        .join(Sequence, Sequence.current_revision_id == Placement.revision_id)
        .where(Placement.source_id.in_(list(source_ids)))
        .distinct()
        .order_by(Placement.source_start)
    ).all()
    merged: dict[uuid.UUID, list] = {}
    for source_id, start, end in rows:
        parts = merged.setdefault(source_id, [])
        if parts and start <= parts[-1][1]:
            parts[-1] = (parts[-1][0], max(parts[-1][1], end))
        else:
            parts.append((start, end))
    return merged


def ranges_ever_shown(session, source_id: uuid.UUID) -> set[tuple[int, int]]:
    """Every range any revision of any document shows as a clip."""
    found = set()
    for start, end, cuts in session.execute(
        select(Placement.source_start, Placement.source_end, Placement.cuts).where(Placement.source_id == source_id)
    ):
        bounds = (start, *cuts, end)
        found.update(zip(bounds, bounds[1:]))
    return found
