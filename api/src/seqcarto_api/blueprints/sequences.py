from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import timezone

from flask import Blueprint, g, jsonify, request
from flask_jwt_extended import get_jwt_identity
from seqcarto_core.kinds import BY_ID
from seqcarto_core.model import Placement as CorePlacement
from seqcarto_core.placement import insert as insert_placements, is_boundary, remove_range, slice_range
from seqcarto_core import Heading, add_cut, build_outline, clips, outline_level, remove_cut, sequence_length
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..database import get_session
from ..deletion import delete_document
from ..documents import automatic_cuts, order_variants, create_document, free_title, order_pictures
from ..events import publish
from ..models import (
    AnalysisRun,
    AnalysisStatus,
    Feature,
    ParagraphStyle,
    Placement,
    ProjectMember,
    ProjectRole,
    Sequence,
    SequenceRevision,
    SourceAsset,
    SourceStatus,
    StructureTag,
)
from ..rbac import NotFound, require_project_role
from ..rules import (
    PARAGRAPH_LEVEL,
    effective_outline_level,
    merge_level_names,
    merge_page,
    parse_runs,
    parse_style_patch,
)
from ..tasks_client import enqueue_clip_render, enqueue_video_analysis
from .sources import _resolve_project_for_source

bp = Blueprint("sequences", __name__)

STYLE_TARGETS = ("paragraph", "character")

def _style_dict(style: ParagraphStyle) -> dict:
    return {"id": str(style.id), "target": style.target, "name": style.name, "attributes": style.attributes}


def _feature_dict(feature: Feature) -> dict:
    return {
        "id": str(feature.id),
        "type": feature.type,
        "start": feature.start,
        "end": feature.end,
        "properties": feature.properties,
        "style_id": str(feature.style_id) if feature.style_id else None,
        "origin": feature.origin,
    }


def _sequence_dict(sequence: Sequence) -> dict:
    return {
        "id": str(sequence.id),
        "project_id": str(sequence.project_id),
        "title": sequence.title,
        "profile": sequence.profile.value,
        "current_revision_id": str(sequence.current_revision_id) if sequence.current_revision_id else None,
        "styles": [_style_dict(s) for s in sequence.styles],
        "features": [_feature_dict(f) for f in sequence.clip_features],
        "page": sequence.page or {},
        "hierarchy_profile": sequence.hierarchy_profile or {},
    }


def _summary_dict(sequence: Sequence, revision: SequenceRevision | None) -> dict:
    length = _revision_length(revision) if revision is not None else 0
    changed = max((t for t in (sequence.updated_at, revision and revision.created_at) if t), default=None)
    return {
        "id": str(sequence.id),
        "project_id": str(sequence.project_id),
        "title": sequence.title,
        "profile": sequence.profile.value,
        "length": length,
        "changed_at": changed.replace(tzinfo=changed.tzinfo or timezone.utc).isoformat() if changed else None,
        # in order, each once
        "source_ids": list(dict.fromkeys(str(p.source_id) for p in revision.placements)) if revision is not None else [],
        "paragraphs": sorted({t.at for t in revision.tags if t.level == PARAGRAPH_LEVEL}) if revision is not None else [],
        "hierarchy": _outline(revision, length) if revision is not None else [],
    }


def _outline(revision: SequenceRevision, total_length: int) -> list[dict]:
    """The sections the headed paragraphs open (Bauprompt section 4): the
    same nesting the table of contents, the roll and the page show."""
    sequence = revision.sequence
    paragraph_styles = {s.id: s for s in sequence.styles if s.target == "paragraph"} if sequence else {}
    names = (sequence.hierarchy_profile or {}) if sequence else {}
    headings = []
    for tag in revision.tags:
        rank = effective_outline_level(tag, paragraph_styles)
        if rank is not None:
            headings.append(Heading(tag_id=str(tag.id), at=tag.at, ordinal=tag.ordinal, rank=rank, title=tag.title))
    return [
        {
            "tag_id": section.tag_id,
            "level": section.level,
            "level_name": names.get(str(section.level)) or None,
            "address": address,
            "title": section.title,
            "start": section.start,
            "end": section.end,
            "parent_index": section.parent_index,
        }
        for section, address in build_outline(headings, total_length)
    ]


def _revision_dict(revision: SequenceRevision) -> dict:
    core_placements = [p.to_core() for p in revision.placements]
    total_length = sequence_length(core_placements)
    return {
        "id": str(revision.id),
        "sequence_id": str(revision.sequence_id),
        "parent_revision_id": str(revision.parent_revision_id) if revision.parent_revision_id else None,
        "length": total_length,
        "placements": [
            {
                "id": str(p.id),
                "source_id": str(p.source_id),
                "source_start": p.source_start,
                "source_end": p.source_end,
                "cuts": p.cuts or [],
            }
            for p in revision.placements
        ],
        "tags": [
            {
                "id": str(t.id),
                "at": t.at,
                "ordinal": t.ordinal,
                "level": t.level,
                "title": t.title,
                "origin": t.origin,
                "style_id": str(t.style_id) if t.style_id else None,
                "char_style_id": str(t.char_style_id) if t.char_style_id else None,
                "style": t.style,
                "runs": t.runs or [],
            }
            for t in revision.tags
        ],
        "hierarchy": _outline(revision, total_length),
    }


def _tag_copy(t: StructureTag) -> dict:
    return {
        "at": t.at, "ordinal": t.ordinal, "level": t.level, "title": t.title, "origin": t.origin,
        "style_id": t.style_id, "char_style_id": t.char_style_id, "style": t.style, "runs": t.runs or [],
    }


def _revision_length(revision: SequenceRevision) -> int:
    return sequence_length([p.to_core() for p in revision.placements])


def _fork_revision(
    session,
    sequence: Sequence,
    base: SequenceRevision,
    tags: list[dict],
    placements_from: SequenceRevision | None = None,
    placements: list | None = None,
) -> SequenceRevision:
    """Every structure edit creates a new revision cloning the base
    revision's placements, with a caller-computed final tag set --
    Bauprompt section 9: a write names its starting revision and is
    rejected (409) rather than silently merged if the sequence has
    moved on, never mutated in place."""

    new_revision = SequenceRevision(sequence_id=sequence.id, parent_revision_id=base.id)
    session.add(new_revision)
    session.flush()

    # `placements`: changed ones (core's), instead of the base's
    if placements is None:
        placements = [p.to_core() for p in (placements_from or base).placements]
    for index, placement in enumerate(placements):
        session.add(
            Placement(
                revision_id=new_revision.id,
                order_index=index,
                source_id=uuid.UUID(placement.source),
                source_start=placement.source_start,
                source_end=placement.source_end,
                cuts=list(placement.cuts),
            )
        )
    for tag in tags:
        session.add(
            StructureTag(
                revision_id=new_revision.id,
                at=tag["at"],
                ordinal=tag.get("ordinal", 0),
                level=tag["level"],
                title=tag["title"],
                origin=tag["origin"],
                style_id=tag.get("style_id"),
                char_style_id=tag.get("char_style_id"),
                style=tag.get("style") or {},
                runs=tag.get("runs") or [],
            )
        )
    sequence.current_revision_id = new_revision.id
    return new_revision


def _check_expected_revision(sequence: Sequence, body: dict):
    """Returns (revision, None) on a match, or (None, (response, status))
    to return straight from the view on a mismatch or missing id."""

    expected = body.get("expected_revision_id")
    if not expected:
        return None, (jsonify(error="expected_revision_id is required"), 400)
    if sequence.current_revision_id is None or str(sequence.current_revision_id) != expected:
        return None, (jsonify(error="sequence has moved on since expected_revision_id"), 409)
    return get_session().get(SequenceRevision, sequence.current_revision_id), None


def _resolve_style_id(session, sequence: Sequence, raw, target: str):
    """Validates an incoming style_id (None clears it) against this
    sequence's own styles of the given target. Returns (style_id_or_None,
    None) on success, or (None, (response, status)) to return straight
    from the view."""

    if raw is None:
        return None, None
    try:
        style_uuid = uuid.UUID(raw)
    except (ValueError, TypeError):
        return None, (jsonify(error="style_id must be a valid id or null"), 400)
    style = session.get(ParagraphStyle, style_uuid)
    if style is None or style.sequence_id != sequence.id or style.target != target:
        return None, (jsonify(error="style not found on this sequence"), 404)
    return style_uuid, None


def _check_char_style_link(session, sequence: Sequence, target: str, attributes: dict):
    """A paragraph style's "charStyleId" must name a character style of
    the same sequence (or be null to unlink)."""

    if "charStyleId" not in attributes or attributes["charStyleId"] is None:
        return None
    if target != "paragraph":
        return jsonify(error="only paragraph styles link a character style"), 400
    _, error = _resolve_style_id(session, sequence, attributes["charStyleId"], "character")
    return error


def _resolve_project_for_sequence(session, **kwargs) -> uuid.UUID:
    raw = kwargs.get("sequence_id")
    try:
        sequence_id = uuid.UUID(raw)
    except (ValueError, TypeError) as exc:
        raise NotFound() from exc
    sequence = session.get(Sequence, sequence_id)
    if sequence is None:
        raise NotFound()
    g.current_sequence = sequence
    return sequence.project_id


@bp.post("/api/projects/<project_id>/sequences")
@require_project_role(ProjectRole.EDITOR)
def create_sequence(project_id: str):
    """Creates a sequence from a single ready source, as one placement
    spanning the whole source -- Bauauftrag section 0's 'first
    end-to-end video case'. Splitting/reordering/inserting other
    sources happens via later revisions, not at creation time."""

    body = request.get_json(force=True, silent=True) or {}
    title = (body.get("title") or "").strip()
    if not title:
        return jsonify(error="title is required"), 400
    try:
        source_id = uuid.UUID(body.get("source_id"))
    except (ValueError, TypeError):
        return jsonify(error="a valid source_id is required"), 400

    session = get_session()
    source = session.get(SourceAsset, source_id)
    if source is None or source.project_id != g.current_project.id:
        return jsonify(error="source not found in this project"), 404
    if source.status != SourceStatus.READY or source.length is None:
        return jsonify(error="source is not ready for use in a sequence yet"), 409

    sequence = create_document(session, source, title)
    return _answer(session, sequence, 201)


@bp.post("/api/sources/<source_id>/default-document")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_source)
def create_default_document(source_id: str):
    """A document as the automatic analysis suggests it: the raw sequence's
    name as its title, cut into clips where the analysis cuts the film. A
    raw sequence not analysed yet is analysed first (202), and the worker
    makes the document at the end."""
    session = get_session()
    source = g.current_source
    if source.status == SourceStatus.READY and source.length:
        title = free_title(session, source.project_id, source.original_filename)
        return _answer(session, create_document(session, source, title, title_paragraph=True), 201)
    run = AnalysisRun(source_id=source.id, kind="video_analysis", params={"create_document": True}, status=AnalysisStatus.WAITING)
    session.add(run)
    session.commit()
    enqueue_video_analysis(str(source.id), str(run.id))
    publish("analysis_run", "created", {"id": str(run.id), "source_id": str(source.id)}, project_id=source.project_id)
    return jsonify(analysis_run_id=str(run.id)), 202


def _order_pictures(session, revision: SequenceRevision) -> list[str]:
    """Commits, and has the worker draw the clips that have no picture yet;
    returns the runs to wait for."""
    waiting_for, new = order_pictures(session, revision)
    session.commit()
    for run in new:
        enqueue_clip_render(str(run.id))
        publish(
            "analysis_run", "created", {"id": str(run.id), "source_id": str(run.source_id)}, project_id=run.source.project_id
        )
    return [str(r.id) for r in waiting_for]


def _answer(session, sequence: Sequence, status: int = 200):
    revision = session.get(SequenceRevision, sequence.current_revision_id)
    runs = _order_pictures(session, revision)
    out = _sequence_dict(sequence)
    out["current_revision"] = _revision_dict(revision)
    out["picture_runs"] = runs
    return jsonify(out), status


# A cut leaves both clips at least as long as their kind's shortest clip
# (seqcarto_core.kinds: a fifth of a second of film, a codon, ...).
def _shortest(session, source_id: str) -> int:
    source = session.get(SourceAsset, uuid.UUID(source_id))
    return BY_ID[source.kind].min_clip if source is not None and source.kind in BY_ID else 200


@bp.post("/api/sequences/<sequence_id>/clips/split")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def split_clip(sequence_id: str):
    """Cuts the clip at sequence position `at` in two, in this document
    only, as a new revision."""
    return _edit_clips(add_cut)


@bp.post("/api/sequences/<sequence_id>/clips/join")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def join_clips(sequence_id: str):
    """Joins the two clips meeting at `at`. Refused while a paragraph or
    text sits there -- it would be in the middle of a clip."""
    return _edit_clips(remove_cut)


def _edit_clips(edit):
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error
    at = body.get("at")
    if isinstance(at, bool) or not isinstance(at, int):
        return jsonify(error="at must be an integer"), 400
    if edit is remove_cut and any(t.at == at for t in revision.tags):
        return jsonify(error="a paragraph or text sits at this boundary"), 409
    try:
        placements = edit([p.to_core() for p in revision.placements], at)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    session = get_session()
    if edit is add_cut and any(c.end - c.start < _shortest(session, c.source) for c in clips(placements) if at in (c.start, c.end)):
        return jsonify(error="too close to the clip's edge"), 400
    _fork_revision(session, sequence, revision, [_tag_copy(t) for t in revision.tags], placements=placements)
    return _answer(session, sequence)


@bp.post("/api/sequences/<sequence_id>/placements")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def insert_raw_sequence(sequence_id: str):
    """Puts a whole raw sequence -- of any kind, from any project the user
    can read -- into the document at `at`, cut as its analysis proposes,
    as a paragraph of its own headed by its name (docs/konzept-
    sequenzarten.md: documents mix raw sequences). What came after `at`
    -- the texts there from `ordinal` on; without it, all but those
    heading the document -- moves on by its length and begins a new
    paragraph."""
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error
    at, ordinal = _int(body.get("at")), _int(body.get("ordinal"))
    if at is None:
        return jsonify(error="at must be an integer"), 400
    session = get_session()
    try:
        source = session.get(SourceAsset, uuid.UUID(str(body.get("source_id"))))
    except ValueError:
        source = None
    user = uuid.UUID(get_jwt_identity())
    if source is None or session.scalar(select(ProjectMember.id).where(ProjectMember.project_id == source.project_id, ProjectMember.user_id == user)) is None:
        return jsonify(error="no such raw sequence"), 404
    if source.status != SourceStatus.READY or not source.length:
        return jsonify(error="the raw sequence is not ready"), 409
    base = [p.to_core() for p in revision.placements]
    if not (0 <= at <= sequence_length(base) and is_boundary(base, at)):
        return jsonify(error="at is not a clip boundary of the document"), 400
    length = source.length
    added = CorePlacement(id=str(uuid.uuid4()), source=str(source.id), source_start=0, source_end=length, cuts=tuple(automatic_cuts(session, source)))
    placements = insert_placements(base, at, [added], lambda: str(uuid.uuid4()))
    # what begins at `at` follows the inserted raw sequence (at the very
    # start, the title and whatever heads the document stay first)
    tags = []
    for t in revision.tags:
        copy = _tag_copy(t)
        if t.at > at or (t.at == at and (t.ordinal >= ordinal if ordinal is not None else at > 0)):
            copy["at"] += length
        tags.append(copy)
    here = [t for t in tags if t["at"] == at]
    first = max((t["ordinal"] for t in here), default=-1) + 1
    heading = next((st.id for st in sequence.styles if st.target == "paragraph" and st.name == "H2"), None)
    tags.append({"at": at, "ordinal": first, "level": 1, "title": source.original_filename, "origin": "manual", "style_id": heading, "char_style_id": None, "style": {}, "runs": []})
    tags.append({"at": at, "ordinal": first + 1, "level": 1, "title": "", "origin": "manual", "style_id": None, "char_style_id": None, "style": {}, "runs": []})
    if at < sequence_length(base) and not any(t["at"] == at + length for t in tags):
        tags.append({"at": at + length, "ordinal": 0, "level": 1, "title": "", "origin": "manual", "style_id": None, "char_style_id": None, "style": {}, "runs": []})
    _shift_features(session, sequence, at, length)
    _fork_revision(session, sequence, revision, tags, placements=placements)
    return _answer(session, sequence)


# --- stretches of a document: copy elsewhere, take out (docs/konzept-
# rohsequenzen.md section 5). A stretch is [start, end) between clip
# boundaries plus the texts the selection holds there; the clipboard keeps
# its address, a revision, so what was cut stays pasteable.

def _shift_features(session, sequence: Sequence, at: int, length: int) -> None:
    """Clip formats move with what they format when `length` is inserted at
    `at`; one over `at` is parted there and does not take in what comes."""
    for f in list(sequence.clip_features):
        if f.start >= at:
            f.start += length
            if f.end is not None:
                f.end += length
        elif f.end is not None and f.end > at:
            session.add(Feature(
                sequence_id=f.sequence_id, source_id=f.source_id, type=f.type, origin=f.origin, style_id=f.style_id,
                start=at + length, end=f.end + length, properties=dict(f.properties or {}),
            ))
            f.end = at


def _numbered(tags: list[dict]) -> list[dict]:
    """Ordinals 0, 1, ... at each position, in the order (at, group, ordinal)."""
    tags.sort(key=lambda t: (t["at"], t.pop("_group", 0), t["ordinal"]))
    seen: dict[int, int] = {}
    for t in tags:
        t["ordinal"] = seen.get(t["at"], 0)
        seen[t["at"]] = t["ordinal"] + 1
    return tags


def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _formats(raw) -> list[tuple] | None:
    """Clip formats a clipboard carries: (type, start, end, properties,
    style id, origin); None if they aren't such."""
    if not isinstance(raw, list) or len(raw) > 5000:
        return None
    out = []
    for f in raw:
        if not isinstance(f, dict):
            return None
        kind, start, end, properties = f.get("type"), _int(f.get("start")), f.get("end"), f.get("properties") or {}
        if not isinstance(kind, str) or not 0 < len(kind) <= 64 or start is None or (end is not None and _int(end) is None) or not isinstance(properties, dict):
            return None
        out.append((kind, start, end, properties, _uuid_or_none(f.get("style_id")), "manual"))
    return out


def _style_mapper(session, origin: Sequence, target: Sequence):
    """Origin's style ids -> target's: the style of the same name and kind,
    else a copy of it."""
    if origin.id == target.id:
        return lambda style_id: style_id
    theirs = {s.id: s for s in origin.styles}
    ours = {(s.target, s.name): s for s in target.styles}
    mapped: dict[uuid.UUID, uuid.UUID] = {}

    def own(style_id):
        if style_id is None or style_id not in theirs:
            return None
        if style_id not in mapped:
            s = theirs[style_id]
            here = ours.get((s.target, s.name))
            if here is None:
                here = ParagraphStyle(id=uuid.uuid4(), sequence_id=target.id, target=s.target, name=s.name, attributes=dict(s.attributes or {}))
                session.add(here)
                ours[(s.target, s.name)] = here
                mapped[style_id] = here.id
                linked = own(_uuid_or_none(here.attributes.get("charStyleId")))
                if linked is None:
                    here.attributes.pop("charStyleId", None)
                else:
                    here.attributes["charStyleId"] = str(linked)
            mapped[style_id] = here.id
        return mapped[style_id]

    return own


@bp.post("/api/sequences/<sequence_id>/range/paste")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def paste_range(sequence_id: str):
    """Puts a stretch of a document -- this one or another the user can
    read, in any project -- at `at`, after the texts there before
    `ordinal`: its clips with their cuts, its texts and paragraphs, their
    styles (the target's of the same name, else copied), its clip formats.
    What followed moves on by its length. Raw sequences of another project
    become visible here with it."""
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error
    at, ordinal, origin = _int(body.get("at")), _int(body.get("ordinal")), body.get("from")
    if at is None or not isinstance(origin, dict):
        return jsonify(error="at and from are required"), 400
    a, b, wanted = _int(origin.get("start")), _int(origin.get("end")), origin.get("tags") or []
    if a is None or b is None or a >= b or not isinstance(wanted, list):
        return jsonify(error="from needs start < end and a list of tags"), 400
    session = get_session()
    other = session.get(Sequence, _uuid_or_none(origin.get("sequence_id")))
    source_revision = session.get(SequenceRevision, _uuid_or_none(origin.get("revision_id")))
    user = uuid.UUID(get_jwt_identity())
    if (
        other is None or source_revision is None or source_revision.sequence_id != other.id
        or session.scalar(select(ProjectMember.id).where(ProjectMember.project_id == other.project_id, ProjectMember.user_id == user)) is None
    ):
        return jsonify(error="no such document"), 404

    theirs = [p.to_core() for p in source_revision.placements]
    base = [p.to_core() for p in revision.placements]
    if not (0 <= a < b <= sequence_length(theirs) and is_boundary(theirs, a) and is_boundary(theirs, b)):
        return jsonify(error="the stretch does not lie between clip boundaries"), 400
    if not (0 <= at <= sequence_length(base) and is_boundary(base, at)):
        return jsonify(error="at is not a clip boundary of the document"), 400
    new_id = lambda: str(uuid.uuid4())  # noqa: E731
    added = [replace(p, id=new_id()) for p in slice_range(theirs, a, b, new_id)]
    placements = insert_placements(base, at, added, new_id)
    length = b - a

    here = [t for t in revision.tags if t.at == at]
    if ordinal is None:
        ordinal = len(here)
    tags = []
    for t in revision.tags:
        copy = _tag_copy(t)
        if t.at > at or (t.at == at and t.ordinal >= ordinal):
            copy["at"] += length
            copy["_group"] = 1
        tags.append(copy)
    own = _style_mapper(session, other, sequence)
    wanted = {str(w) for w in wanted}
    for t in source_revision.tags:
        if str(t.id) in wanted and a <= t.at <= b:
            tags.append({**_tag_copy(t), "at": at + t.at - a, "style_id": own(t.style_id), "char_style_id": own(t.char_style_id),
                         "origin": "manual", "_group": 0 if t.at == b else 1})
    for t in tags:  # those staying before the pasted ones at `at`
        if t["at"] == at and "_group" not in t:
            t["_group"] = -1
    # the formats: the document's as it is now, if the stretch is of now;
    # else as the clipboard took them (a cut deleted them, they keep no
    # history) -- read before this document's own move, it may be the origin
    if source_revision.id == other.current_revision_id:
        formats = [(f.type, f.start, f.end, dict(f.properties or {}), f.style_id, f.origin) for f in other.clip_features]
    else:
        formats = _formats(origin.get("features") or [])
        if formats is None:
            return jsonify(error="features must be a list of clip formats"), 400
    _shift_features(session, sequence, at, length)
    for kind, start, end, properties, style_id, made in formats:
        if start < b and (end if end is not None else start + 1) > a:
            session.add(Feature(
                sequence_id=sequence.id, type=kind, origin=made, style_id=own(style_id),
                start=at + max(start, a) - a, end=None if end is None else at + min(end, b) - a, properties=properties,
            ))
    _fork_revision(session, sequence, revision, _numbered(tags), placements=placements)
    return _answer(session, sequence)


@bp.post("/api/sequences/<sequence_id>/range/delete")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def delete_range(sequence_id: str):
    """Takes the stretch [start, end) out of the document -- its clips and
    the texts `tags` names; texts inside it that weren't named stay, at
    `start`. What followed moves up."""
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error
    a, b, wanted = _int(body.get("start")), _int(body.get("end")), body.get("tags") or []
    if a is None or b is None or not isinstance(wanted, list):
        return jsonify(error="start, end and tags are required"), 400
    base = [p.to_core() for p in revision.placements]
    if not (0 <= a < b <= sequence_length(base) and is_boundary(base, a) and is_boundary(base, b)):
        return jsonify(error="the stretch does not lie between clip boundaries"), 400
    if b - a == sequence_length(base):
        return jsonify(error="a document keeps at least one clip"), 409
    placements = remove_range(base, a, b, lambda: str(uuid.uuid4()))
    length = b - a
    wanted = {str(w) for w in wanted}
    tags = []
    for t in revision.tags:
        if str(t.id) in wanted and a <= t.at <= b:
            continue
        copy = _tag_copy(t)
        if t.at > a:
            copy["_group"] = 2 if t.at >= b else 1
            copy["at"] = max(a, t.at - length)
        tags.append(copy)
    session = get_session()
    for f in list(sequence.clip_features):
        if (a <= f.start < b) if f.end is None else (a <= f.start and f.end <= b):
            session.delete(f)
            continue
        if f.start >= b:
            f.start -= length
        elif f.start > a:
            f.start = a
        if f.end is not None:
            f.end = f.end - length if f.end >= b else min(f.end, a) if f.end > a else f.end
    _fork_revision(session, sequence, revision, _numbered(tags), placements=placements)
    return _answer(session, sequence)


@bp.post("/api/sequences/<sequence_id>/clips/pictures")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def order_clip_pictures(sequence_id: str):
    """Has the pictures drawn this document's clips lack (e.g. after an
    undo, or made from an analysis whose clips were edited since)."""
    session = get_session()
    sequence = g.current_sequence
    if sequence.current_revision_id is None:
        return jsonify(picture_runs=[])
    revision = session.get(SequenceRevision, sequence.current_revision_id)
    body = request.get_json(force=True, silent=True) or {}
    variants = body.get("variants") or []
    if not isinstance(variants, list) or len(variants) > 5000 or not all(
        isinstance(v, list) and len(v) in (3, 4) and all(isinstance(x, int) and not isinstance(x, bool) for x in v[:2]) and isinstance(v[2], str) and len(v[2]) <= 200
        and (len(v) == 3 or _uuid_or_none(v[3]) is not None)
        for v in variants
    ):
        return jsonify(error="variants must be [start, end, variant, raw sequence] lists"), 400
    runs = _order_pictures(session, revision)
    for run in order_variants(session, revision, [(v[0], v[1], v[2], _uuid_or_none(v[3]) if len(v) == 4 else None) for v in variants]):
        session.commit()
        enqueue_clip_render(str(run.id))
        runs.append(str(run.id))
    return jsonify(picture_runs=runs)


@bp.get("/api/projects/<project_id>/sequences")
@require_project_role(ProjectRole.READER)
def list_sequences(project_id: str):
    """For an overview: what a card shows, without the texts and styles."""
    session = get_session()
    sequences = session.scalars(
        select(Sequence).where(Sequence.project_id == g.current_project.id).options(selectinload(Sequence.styles))
    ).all()
    revisions = {
        r.id: r
        for r in session.scalars(
            select(SequenceRevision)
            .where(SequenceRevision.id.in_([s.current_revision_id for s in sequences if s.current_revision_id]))
            .options(selectinload(SequenceRevision.tags), selectinload(SequenceRevision.placements))
        )
    }
    summaries = [_summary_dict(s, revisions.get(s.current_revision_id)) for s in sequences]
    return jsonify(sorted(summaries, key=lambda s: s["changed_at"] or "", reverse=True))


@bp.get("/api/sequences/<sequence_id>")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_sequence)
def get_sequence(sequence_id: str):
    sequence = g.current_sequence
    revision = (
        get_session().get(SequenceRevision, sequence.current_revision_id)
        if sequence.current_revision_id is not None
        else None
    )
    body = _sequence_dict(sequence)
    body["current_revision"] = _revision_dict(revision) if revision is not None else None
    return jsonify(body)


@bp.delete("/api/sequences/<sequence_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def delete_sequence(sequence_id: str):
    """The document and its history. The raw sequences it refers to stay,
    and can be deleted once no document refers to them."""
    session = get_session()
    delete_document(session, g.current_sequence.id)
    session.commit()
    return "", 204


@bp.post("/api/sequences/<sequence_id>/copy")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def copy_sequence(sequence_id: str):
    """A second document with the same content in the same project: its own
    texts, styles and formatting, referring to the same raw sequences.
    Starts its own history."""
    original = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    title = body.get("title", f"{original.title} (Kopie)")
    if not isinstance(title, str) or not title.strip():
        return jsonify(error="title must not be empty"), 400

    session = get_session()
    copy = Sequence(
        project_id=original.project_id, title=title.strip()[:255], profile=original.profile,
        hierarchy_profile=dict(original.hierarchy_profile or {}), page=dict(original.page or {}),
    )
    session.add(copy)
    session.flush()

    # its own styles: changing one here must not change the original
    styles = {}
    for style in original.styles:
        styles[style.id] = ParagraphStyle(
            id=uuid.uuid4(), sequence_id=copy.id, target=style.target, name=style.name, attributes=dict(style.attributes or {}),
            # in the order the original shows them
            created_at=style.created_at,
        )
    for style in styles.values():
        linked = style.attributes.get("charStyleId")
        target = styles.get(_uuid_or_none(linked))
        if target is not None:
            style.attributes["charStyleId"] = str(target.id)
        else:
            style.attributes.pop("charStyleId", None)
    session.add_all(styles.values())
    session.flush()

    def own(style_id):
        return styles[style_id].id if style_id in styles else None

    for f in original.clip_features:
        session.add(Feature(
            sequence_id=copy.id, source_id=f.source_id, type=f.type, start=f.start, end=f.end,
            properties=dict(f.properties or {}), origin=f.origin, style_id=own(f.style_id),
        ))
    base = session.get(SequenceRevision, original.current_revision_id) if original.current_revision_id else None
    revision = SequenceRevision(sequence_id=copy.id)
    session.add(revision)
    session.flush()
    if base is not None:
        for p in base.placements:
            session.add(Placement(
                revision_id=revision.id, order_index=p.order_index, source_id=p.source_id,
                source_start=p.source_start, source_end=p.source_end, cuts=list(p.cuts or []),
            ))
        for t in base.tags:
            tag = {**_tag_copy(t), "style_id": own(t.style_id), "char_style_id": own(t.char_style_id)}
            session.add(StructureTag(revision_id=revision.id, **tag))
    copy.current_revision_id = revision.id
    session.commit()

    out = _sequence_dict(copy)
    out["current_revision"] = _revision_dict(revision)
    return jsonify(out), 201


def _uuid_or_none(value) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        return None


@bp.patch("/api/sequences/<sequence_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def update_sequence(sequence_id: str):
    # The sequence's own title is just "ganz normaler Text der editiert
    # werden kann" -- found live: Heimo wants the page's leading title
    # editable in place like any other text, not a separate static field
    # only settable at creation time.
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    if "title" in body:
        title = (body.get("title") or "").strip()
        if not title:
            return jsonify(error="title must not be empty"), 400
        sequence.title = title
    if "page" in body:
        page, page_error = merge_page(sequence.page, body["page"])
        if page_error:
            return jsonify(error=page_error), 400
        sequence.page = page
    if "hierarchy_profile" in body:
        names, names_error = merge_level_names(sequence.hierarchy_profile, body["hierarchy_profile"])
        if names_error:
            return jsonify(error=names_error), 400
        sequence.hierarchy_profile = names
    get_session().commit()
    revision = (
        get_session().get(SequenceRevision, sequence.current_revision_id)
        if sequence.current_revision_id is not None
        else None
    )
    out = _sequence_dict(sequence)
    out["current_revision"] = _revision_dict(revision) if revision is not None else None
    return jsonify(out)


@bp.post("/api/sequences/<sequence_id>/tags")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def add_tag(sequence_id: str):
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error

    try:
        at = int(body.get("at"))
        level = int(body.get("level", 1))
        ordinal = int(body["ordinal"]) if body.get("ordinal") is not None else None
    except (TypeError, ValueError):
        return jsonify(error="at, level and ordinal must be integers"), 400
    # Checked here, not only by build_hierarchy when the revision is next
    # read -- found live: a tag past the end got stored and every later
    # GET of the sequence failed with a 500.
    if not 0 <= at <= _revision_length(revision):
        return jsonify(error="at must be within the sequence"), 400
    # Empty is a real, intended value here, not an omission: a new
    # paragraph boundary from Return starts out as blank, un-styled
    # "Normal Text" that the caller types into afterwards -- it isn't
    # implicitly a heading just because level defaults to 1.
    # Kept verbatim: leading spaces and tabs are typed text, too.
    title = body.get("title") or ""
    if not isinstance(title, str):
        return jsonify(error="title must be a string"), 400

    session = get_session()
    style_id, error = _resolve_style_id(session, sequence, body.get("style_id"), "paragraph")
    if error:
        return error
    char_style_id, error = _resolve_style_id(session, sequence, body.get("char_style_id"), "character")
    if error:
        return error

    tags = [
        _tag_copy(t)
        for t in revision.tags
    ]
    # `ordinal` inserts before whatever sits at that place in the order at
    # this position (shifting it back); without one, the new tag goes last.
    same_position = [t for t in tags if t["at"] == at]
    if ordinal is None:
        ordinal = max((t["ordinal"] for t in same_position), default=-1) + 1
    else:
        for t in same_position:
            if t["ordinal"] >= ordinal:
                t["ordinal"] += 1
    runs, error = parse_runs(body.get("runs") or [], title)
    if error:
        return jsonify(error=error), 400
    # direct paragraph formatting from the start -- e.g. a paragraph that
    # begins on a new page (Ctrl+Enter), in the same revision
    own_style, error = parse_style_patch(body.get("style") or {})
    if error:
        return jsonify(error=error), 400
    tags.append({
        "at": at, "ordinal": ordinal, "level": level, "title": title, "origin": "manual",
        "style_id": style_id, "char_style_id": char_style_id, "style": own_style, "runs": runs,
    })

    new_revision = _fork_revision(session, sequence, revision, tags)
    session.commit()

    out = _sequence_dict(sequence)
    out["current_revision"] = _revision_dict(new_revision)
    return jsonify(out), 201


@bp.delete("/api/sequences/<sequence_id>/tags/<tag_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def delete_tag(sequence_id: str, tag_id: str):
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error

    remaining = [
        _tag_copy(t)
        for t in revision.tags
        if str(t.id) != tag_id
    ]
    if len(remaining) == len(revision.tags):
        return jsonify(error="tag not found on the current revision"), 404

    session = get_session()
    new_revision = _fork_revision(session, sequence, revision, remaining)
    session.commit()

    out = _sequence_dict(sequence)
    out["current_revision"] = _revision_dict(new_revision)
    return jsonify(out)


@bp.patch("/api/sequences/<sequence_id>/tags/<tag_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def move_tag(sequence_id: str, tag_id: str):
    """Updates an existing tag in place rather than delete+add -- keeps
    whichever of `at`/`title`/`level` the caller didn't send, on a new
    revision like every other structure edit. This is also how a
    document-editor-style promote/demote (cut <-> heading) and an inline
    title rename both work: same endpoint, just a different subset of
    fields in the body."""

    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error

    has_at = "at" in body
    has_title = "title" in body
    has_level = "level" in body
    has_style = "style" in body
    has_style_id = "style_id" in body
    has_char_style_id = "char_style_id" in body
    has_runs = "runs" in body
    has_ordinal = "ordinal" in body
    if not (has_at or has_title or has_level or has_style or has_style_id or has_char_style_id or has_runs or has_ordinal):
        return jsonify(
            error="at least one of at, ordinal, title, level, style, style_id, char_style_id, runs must be given"
        ), 400

    ordinal = None
    if has_ordinal:
        try:
            ordinal = int(body["ordinal"])
        except (TypeError, ValueError):
            return jsonify(error="ordinal must be an integer"), 400

    at = None
    if has_at:
        try:
            at = int(body["at"])
        except (TypeError, ValueError):
            return jsonify(error="at must be an integer"), 400
        if not 0 <= at <= _revision_length(revision):
            return jsonify(error="at must be within the sequence"), 400

    level = None
    if has_level:
        try:
            level = int(body["level"])
        except (TypeError, ValueError):
            return jsonify(error="level must be an integer"), 400
        if level < 1:
            return jsonify(error="level must be >= 1"), 400

    title = None
    if has_title:
        title = body["title"]
        if not isinstance(title, str):
            return jsonify(error="title must be a string"), 400

    style_patch = None
    if has_style:
        style_patch = body["style"]
        if not isinstance(style_patch, dict):
            return jsonify(error="style must be an object"), 400

    session = get_session()
    new_style_id = None
    if has_style_id:
        new_style_id, error = _resolve_style_id(session, sequence, body.get("style_id"), "paragraph")
        if error:
            return error
    new_char_style_id = None
    if has_char_style_id:
        new_char_style_id, error = _resolve_style_id(session, sequence, body.get("char_style_id"), "character")
        if error:
            return error

    found = False
    tags = []
    for t in revision.tags:
        if str(t.id) == tag_id:
            found = True
            # style is a shallow merge (set a key to null to clear it), not
            # a replace -- changing just the color shouldn't drop the font.
            merged_style = {**t.style, **style_patch} if has_style else t.style
            merged_style = {k: v for k, v in merged_style.items() if v is not None}
            new_title = title if has_title else t.title
            if has_runs:
                runs, error = parse_runs(body["runs"], new_title)
                if error:
                    return jsonify(error=error), 400
            else:
                # a text change without new runs: keep what still fits
                runs, _ = parse_runs(t.runs or [], new_title)
            moved = {
                "at": at if has_at else t.at,
                "ordinal": t.ordinal,
                "level": level if has_level else t.level,
                "title": title if has_title else t.title,
                "origin": t.origin,
                "style_id": new_style_id if has_style_id else t.style_id,
                "char_style_id": new_char_style_id if has_char_style_id else t.char_style_id,
                "style": merged_style,
                "runs": runs,
            }
        else:
            tags.append(_tag_copy(t))
    if not found:
        return jsonify(error="tag not found on the current revision"), 404
    if has_at or has_ordinal:
        # Moved within the order (a section boundary moved, Bauprompt section
        # 8): with an ordinal it goes before whatever holds that place at its
        # position (shifting it back), without one it goes last there.
        same_position = [t for t in tags if t["at"] == moved["at"]]
        if has_ordinal:
            for t in same_position:
                if t["ordinal"] >= ordinal:
                    t["ordinal"] += 1
            moved["ordinal"] = ordinal
        elif has_at and moved["at"] != next(t.at for t in revision.tags if str(t.id) == tag_id):
            moved["ordinal"] = max((t["ordinal"] for t in same_position), default=-1) + 1
    tags.append(moved)

    new_revision = _fork_revision(session, sequence, revision, tags)
    session.commit()

    out = _sequence_dict(sequence)
    out["current_revision"] = _revision_dict(new_revision)
    return jsonify(out)


@bp.post("/api/sequences/<sequence_id>/revert")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def revert_to_revision(sequence_id: str):
    """Undo and redo (Bauprompt section 9): makes an earlier revision's
    content -- placements and tags -- current again, as a *new* revision
    on top of the current one. History is never rewritten, and like
    every write it names its starting revision (409 if it moved on)."""

    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error
    try:
        target_id = uuid.UUID(body.get("revision_id"))
    except (ValueError, TypeError):
        return jsonify(error="a valid revision_id is required"), 400

    session = get_session()
    target = session.get(SequenceRevision, target_id)
    if target is None or target.sequence_id != sequence.id:
        return jsonify(error="revision not found on this sequence"), 404

    # a style deleted since then is gone from the restored paragraphs too
    style_ids = {s.id for s in sequence.styles}
    tags = []
    for t in target.tags:
        copy = _tag_copy(t)
        if copy["style_id"] not in style_ids:
            copy["style_id"] = None
        if copy["char_style_id"] not in style_ids:
            copy["char_style_id"] = None
        tags.append(copy)

    new_revision = _fork_revision(session, sequence, revision, tags, placements_from=target)
    session.commit()

    out = _sequence_dict(sequence)
    out["current_revision"] = _revision_dict(new_revision)
    return jsonify(out)


@bp.post("/api/sequences/<sequence_id>/tags/from-suggestions")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def adopt_suggestions(sequence_id: str):
    """Turns an AnalysisRun's cut-candidate suggestions into real
    StructureTags on a new revision -- the 'computed, then editable'
    structure Bauprompt section 4 describes. Suggestion positions are in
    their source's own coordinate space, so each one is relocated into
    sequence-space via whichever placement actually covers it."""

    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    revision, error = _check_expected_revision(sequence, body)
    if error:
        return error

    try:
        run_id = uuid.UUID(body.get("analysis_run_id"))
    except (ValueError, TypeError):
        return jsonify(error="a valid analysis_run_id is required"), 400

    session = get_session()
    run = session.get(AnalysisRun, run_id)
    if run is None or run.source.project_id != sequence.project_id:
        return jsonify(error="analysis run not found"), 404

    # Each adopted cut opens a heading paragraph, by default at outline
    # level 2 (a scene under an act), not the coarsest one: adopted
    # suggestions are individual scene boundaries, not chapter headings.
    try:
        rank = outline_level(int(body.get("level", 2)))
    except (TypeError, ValueError):
        rank = None
    if rank is None:
        return jsonify(error="level must be an outline level 1..9"), 400
    title_prefix = (body.get("title_prefix") or "Szene").strip()

    placements = sorted(revision.placements, key=lambda p: p.order_index)
    offsets = []
    cursor = 0
    for placement in placements:
        offsets.append(cursor)
        cursor += placement.source_end - placement.source_start

    def to_sequence_position(source_position: int) -> int | None:
        for placement, offset in zip(placements, offsets):
            if placement.source_id == run.source_id and placement.source_start <= source_position < placement.source_end:
                return offset + (source_position - placement.source_start)
        return None

    tags = [
        _tag_copy(t)
        for t in revision.tags
    ]
    taken_positions = {t["at"] for t in tags}

    adopted = 0
    for index, suggestion in enumerate(sorted(run.suggestions, key=lambda s: s.position), start=1):
        if suggestion.kind != "cut_candidate":
            continue
        position = to_sequence_position(suggestion.position)
        if position is None or position in taken_positions:
            continue
        tags.append(
            {
                "at": position, "level": PARAGRAPH_LEVEL, "title": f"{title_prefix} {index}",
                "origin": "suggestion", "style_id": None, "style": {"outlineLevel": rank},
            }
        )
        taken_positions.add(position)
        adopted += 1

    new_revision = _fork_revision(session, sequence, revision, tags)
    session.commit()

    out = _sequence_dict(sequence)
    out["current_revision"] = _revision_dict(new_revision)
    out["adopted_count"] = adopted
    return jsonify(out), 201


@bp.get("/api/sequences/<sequence_id>/styles")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_sequence)
def list_styles(sequence_id: str):
    target = request.args.get("target")
    styles = g.current_sequence.styles
    if target:
        styles = [s for s in styles if s.target == target]
    return jsonify([_style_dict(s) for s in styles])


@bp.post("/api/sequences/<sequence_id>/styles")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def create_style(sequence_id: str):
    """Styles are sequence-scoped metadata, not part of a SequenceRevision
    -- no expected_revision_id, no forking: every paragraph referencing a
    style sees an edit to it immediately, which is the whole point."""

    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    target = body.get("target")
    if target not in STYLE_TARGETS:
        return jsonify(error=f"target must be one of {STYLE_TARGETS}"), 400
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify(error="name is required"), 400
    attributes = body.get("attributes") or {}
    if not isinstance(attributes, dict):
        return jsonify(error="attributes must be an object"), 400
    session = get_session()
    error = _check_char_style_link(session, sequence, target, attributes)
    if error:
        return error

    style = ParagraphStyle(sequence_id=sequence.id, target=target, name=name, attributes=attributes)
    session.add(style)
    session.commit()
    return jsonify(_style_dict(style)), 201


@bp.patch("/api/sequences/<sequence_id>/styles/<style_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def update_style(sequence_id: str, style_id: str):
    """The 'apply current formatting to the style' action: the caller
    sends the paragraph's current effective attributes (its local
    override already merged over this style, computed client-side) as
    `attributes`, which lands here on the shared style and so propagates
    to every other paragraph referencing it."""

    sequence = g.current_sequence
    session = get_session()
    try:
        style = session.get(ParagraphStyle, uuid.UUID(style_id))
    except (ValueError, TypeError):
        style = None
    if style is None or style.sequence_id != sequence.id:
        return jsonify(error="style not found on this sequence"), 404

    body = request.get_json(force=True, silent=True) or {}
    if "name" in body:
        name = (body["name"] or "").strip()
        if not name:
            return jsonify(error="name must not be empty"), 400
        style.name = name
    if "attributes" in body:
        patch = body["attributes"]
        if not isinstance(patch, dict):
            return jsonify(error="attributes must be an object"), 400
        error = _check_char_style_link(session, sequence, style.target, patch)
        if error:
            return error
        merged = {**style.attributes, **patch}
        style.attributes = {k: v for k, v in merged.items() if v is not None}
    session.commit()
    return jsonify(_style_dict(style))


@bp.delete("/api/sequences/<sequence_id>/styles/<style_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def delete_style(sequence_id: str, style_id: str):
    sequence = g.current_sequence
    session = get_session()
    try:
        style = session.get(ParagraphStyle, uuid.UUID(style_id))
    except (ValueError, TypeError):
        style = None
    if style is None or style.sequence_id != sequence.id:
        return jsonify(error="style not found on this sequence"), 404

    # The DB's own ON DELETE SET NULL handles this on Postgres, but
    # SQLite (used in tests) only honors FK actions with a pragma this
    # app doesn't set -- clear references explicitly so both backends
    # behave the same, across every revision, not just the current one.
    session.query(StructureTag).filter(StructureTag.style_id == style.id).update({"style_id": None})
    session.query(StructureTag).filter(StructureTag.char_style_id == style.id).update({"char_style_id": None})
    session.query(Feature).filter(Feature.style_id == style.id).update({"style_id": None})
    for other in sequence.styles:
        if other.attributes.get("charStyleId") == str(style.id):
            other.attributes = {k: v for k, v in other.attributes.items() if k != "charStyleId"}
    session.delete(style)
    session.commit()
    return "", 204


# ---------- clip features: the clip-paragraph equivalent of a StructureTag.
# Sequence-scoped like a style, not revision-scoped -- a clip's style
# assignment survives every revision fork untouched, same reasoning as
# styles themselves, so no expected_revision_id/forking here either. ----


@bp.get("/api/sequences/<sequence_id>/features")
@require_project_role(ProjectRole.READER, resolve_project_id=_resolve_project_for_sequence)
def list_features(sequence_id: str):
    feature_type = request.args.get("type")
    features = g.current_sequence.clip_features
    if feature_type:
        features = [f for f in features if f.type == feature_type]
    return jsonify([_feature_dict(f) for f in features])


@bp.post("/api/sequences/<sequence_id>/features")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def create_feature(sequence_id: str):
    sequence = g.current_sequence
    body = request.get_json(force=True, silent=True) or {}
    feature_type = (body.get("type") or "").strip()
    if not feature_type:
        return jsonify(error="type is required"), 400
    try:
        start = int(body.get("start"))
    except (TypeError, ValueError):
        return jsonify(error="start must be an integer"), 400
    end = None
    if body.get("end") is not None:
        try:
            end = int(body["end"])
        except (TypeError, ValueError):
            return jsonify(error="end must be an integer or null"), 400
    properties = body.get("properties") or {}
    if not isinstance(properties, dict):
        return jsonify(error="properties must be an object"), 400

    session = get_session()
    style_id, error = _resolve_style_id(session, sequence, body.get("style_id"), "character")
    if error:
        return error

    feature = Feature(
        sequence_id=sequence.id, type=feature_type, start=start, end=end,
        properties=properties, origin="manual", style_id=style_id,
    )
    session.add(feature)
    session.commit()
    return jsonify(_feature_dict(feature)), 201


@bp.patch("/api/sequences/<sequence_id>/features/<feature_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def update_feature(sequence_id: str, feature_id: str):
    sequence = g.current_sequence
    session = get_session()
    try:
        feature = session.get(Feature, uuid.UUID(feature_id))
    except (ValueError, TypeError):
        feature = None
    if feature is None or feature.sequence_id != sequence.id:
        return jsonify(error="feature not found on this sequence"), 404

    body = request.get_json(force=True, silent=True) or {}
    if "start" in body:
        try:
            feature.start = int(body["start"])
        except (TypeError, ValueError):
            return jsonify(error="start must be an integer"), 400
    if "end" in body:
        if body["end"] is None:
            feature.end = None
        else:
            try:
                feature.end = int(body["end"])
            except (TypeError, ValueError):
                return jsonify(error="end must be an integer or null"), 400
    if "properties" in body:
        patch = body["properties"]
        if not isinstance(patch, dict):
            return jsonify(error="properties must be an object"), 400
        # shallow merge, null clears a key -- same semantics as a tag's style
        merged = {**feature.properties, **patch}
        feature.properties = {k: v for k, v in merged.items() if v is not None}
    if "style_id" in body:
        style_id, error = _resolve_style_id(session, sequence, body.get("style_id"), "character")
        if error:
            return error
        feature.style_id = style_id

    session.commit()
    return jsonify(_feature_dict(feature))


@bp.delete("/api/sequences/<sequence_id>/features/<feature_id>")
@require_project_role(ProjectRole.EDITOR, resolve_project_id=_resolve_project_for_sequence)
def delete_feature(sequence_id: str, feature_id: str):
    sequence = g.current_sequence
    session = get_session()
    try:
        feature = session.get(Feature, uuid.UUID(feature_id))
    except (ValueError, TypeError):
        feature = None
    if feature is None or feature.sequence_id != sequence.id:
        return jsonify(error="feature not found on this sequence"), 404

    session.delete(feature)
    session.commit()
    return "", 204
