"""Removing documents and raw sequences (docs/konzept-rohsequenzen.md).

A document (Sequence) only refers to raw sequences (SourceAsset), through
the placements of its revisions. A raw sequence can go once no document
refers to it any more -- in any revision: an older one can be made current
again by undo.

Rows are deleted with plain statements, children first, not through the
ORM's cascades: a sequence and its current revision reference each other,
as revisions do their parents, which PostgreSQL refuses to delete in any
order, and a long-edited document has tens of thousands of rows that
needn't be loaded for this."""

from __future__ import annotations

import logging
import shutil
import uuid
from collections import defaultdict

from sqlalchemy import delete, or_, select, update

from .models import (
    AnalysisRun,
    Feature,
    ParagraphStyle,
    Placement,
    Sequence,
    SequenceRevision,
    SourceAsset,
    SourceDerivative,
    SourcePart,
    StructureTag,
    Suggestion,
)
from .storage import storage_root

log = logging.getLogger(__name__)


def documents_using(session, source_ids) -> dict[uuid.UUID, list[dict]]:
    """source id -> the documents referring to it, [{id, title, project_id}]."""
    rows = session.execute(
        select(Placement.source_id, Sequence.id, Sequence.title, Sequence.project_id)
        .join(SequenceRevision, Placement.revision_id == SequenceRevision.id)
        .join(Sequence, SequenceRevision.sequence_id == Sequence.id)
        .where(Placement.source_id.in_(list(source_ids)))
        .distinct()
    ).all()
    found = defaultdict(list)
    for source_id, sequence_id, title, project_id in sorted(rows, key=lambda r: r.title.lower()):
        found[source_id].append({"id": str(sequence_id), "title": title, "project_id": str(project_id)})
    return found


def delete_document(session, sequence_id: uuid.UUID) -> None:
    """A document with its whole history; the raw sequences stay."""
    revisions = select(SequenceRevision.id).where(SequenceRevision.sequence_id == sequence_id).scalar_subquery()
    _execute(
        session,
        update(Sequence).where(Sequence.id == sequence_id).values(current_revision_id=None),
        update(SequenceRevision).where(SequenceRevision.sequence_id == sequence_id).values(parent_revision_id=None),
        delete(StructureTag).where(StructureTag.revision_id.in_(revisions)),
        delete(Placement).where(Placement.revision_id.in_(revisions)),
        delete(Feature).where(Feature.sequence_id == sequence_id),
        delete(ParagraphStyle).where(ParagraphStyle.sequence_id == sequence_id),
        delete(SequenceRevision).where(SequenceRevision.sequence_id == sequence_id),
        delete(Sequence).where(Sequence.id == sequence_id),
    )


def delete_raw_sequence(session, source: SourceAsset) -> set[str]:
    """A raw sequence no document refers to. Returns the folders its files
    are in, for `remove_unused_folders` after the commit."""
    runs = select(AnalysisRun.id).where(AnalysisRun.source_id == source.id).scalar_subquery()
    keys = [source.storage_key, *session.scalars(select(SourceDerivative.storage_key).where(SourceDerivative.source_id == source.id))]
    folders = {f for f in map(_folder_of, keys) if f} | {f"sources/{source.project_id}/{source.id}"}
    source_id = source.id
    session.expunge(source)
    _execute(
        session,
        delete(Suggestion).where(Suggestion.analysis_run_id.in_(runs)),
        delete(AnalysisRun).where(AnalysisRun.source_id == source_id),
        delete(Feature).where(Feature.source_id == source_id),
        delete(SourceDerivative).where(SourceDerivative.source_id == source_id),
        delete(SourcePart).where(SourcePart.source_id == source_id),
        delete(SourceAsset).where(SourceAsset.id == source_id),
    )
    return folders


def _execute(session, *statements) -> None:
    for statement in statements:
        session.execute(statement.execution_options(synchronize_session=False))


def _folder_of(key: str) -> str | None:
    """"sources/<project>/<upload or source>" -- where all files of one
    upload, or of one source's analyses, are."""
    parts = key.split("/")
    return "/".join(parts[:3]) if len(parts) > 3 and parts[0] == "sources" and ".." not in parts else None


def remove_unused_folders(session, folders: set[str]) -> list[str]:
    """Deletes the folders nothing refers into any more. Files can belong to
    several raw sequences (a copied row), and deleting one must not take
    them from the others."""
    removed = []
    for folder in sorted(folders):
        path = storage_root() / folder
        if _folder_of(f"{folder}/x") != folder or path.is_symlink() or not path.is_dir():
            continue
        prefix = f"{folder}/"
        in_use = session.scalar(
            select(SourceAsset.id).where(SourceAsset.storage_key.startswith(prefix, autoescape=True)).limit(1)
        ) or session.scalar(
            select(SourceDerivative.id).where(SourceDerivative.storage_key.startswith(prefix, autoescape=True)).limit(1)
        )
        if in_use is not None:
            continue
        try:
            shutil.rmtree(path)
            removed.append(folder)
        except OSError:
            # the rows are gone; files left behind waste space, nothing else
            log.exception("could not remove %s", path)
    return removed
