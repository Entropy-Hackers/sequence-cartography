"""What raw sequences take up on disk, and which of it nothing refers to
any more (docs/konzept-rohsequenzen.md).

Of the files in a raw sequence's folders,
- the original is the uploaded film,
- pictures are what its derivatives name, with their scaled copies
  (storage.scaled_image),
- leftovers are the rest: pictures of earlier analyses, and of clips no
  revision of any document shows any more."""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, or_, select

from .deletion import _folder_of
from .documents import ranges_ever_shown
from .models import DerivativeKind, SourceAsset, SourceDerivative
from .storage import storage_root

log = logging.getLogger(__name__)

# An analysis writes its files before the database knows them.
TOO_YOUNG_SECONDS = 3600
_SCALED = re.compile(r"\.h\d+\.jpg$")


@dataclass
class Usage:
    original: int = 0
    pictures: int = 0
    leftovers: int = 0
    shared: bool = False
    """Another raw sequence has the same files: deleting one frees nothing."""
    leftover_files: list[Path] = field(default_factory=list)
    unneeded: list = field(default_factory=list)
    """Ids of pictures drawn for a document's clips that none shows any more."""
    files: dict[Path, int] = field(default_factory=dict)


def folders_of(source: SourceAsset, derivative_keys) -> set[str]:
    keys = [source.storage_key, *derivative_keys]
    return {f for f in map(_folder_of, keys) if f} | {f"sources/{source.project_id}/{source.id}"}


def _files(folder: Path):
    """(path, size, modified) of every regular file, not following links."""
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    yield from _files(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    stat = entry.stat(follow_symlinks=False)
                    yield Path(entry.path), stat.st_size, stat.st_mtime
    except FileNotFoundError:
        return


def usage_of(session, sources: list[SourceAsset]) -> dict:
    """source id -> Usage."""
    root = storage_root()
    own_keys: dict = {s.id: set() for s in sources}
    unneeded: dict = {s.id: [] for s in sources}
    unneeded_ids = set()
    shown_by: dict = {}
    for d in session.scalars(select(SourceDerivative).where(SourceDerivative.source_id.in_(list(own_keys)))):
        own_keys[d.source_id].add(d.storage_key)
        if d.kind == DerivativeKind.OM_TILE and d.extra.get("on_demand"):
            if d.source_id not in shown_by:
                shown_by[d.source_id] = ranges_ever_shown(session, d.source_id)
            if (d.extra["start_ms"], d.extra["end_ms"]) not in shown_by[d.source_id]:
                unneeded[d.source_id].append(d.id)
                unneeded_ids.add(d.id)
    folders = {s.id: folders_of(s, own_keys[s.id]) for s in sources}

    # what anybody at all refers to in these folders, not only these sources
    everything = set().union(*folders.values()) if folders else set()
    referenced: dict[str, set] = {}
    for model, owner in ((SourceAsset, SourceAsset.id), (SourceDerivative, SourceDerivative.source_id)):
        if not everything:
            break
        inside = or_(*(model.storage_key.startswith(f"{f}/", autoescape=True) for f in everything))
        for row_id, key, source_id in session.execute(select(model.id, model.storage_key, owner).where(inside)):
            if row_id not in unneeded_ids:
                referenced.setdefault(key, set()).add(source_id)
    stems = {str(Path(key).with_suffix("")): owners for key, owners in referenced.items()}

    result = {}
    now = time.time()
    for source in sources:
        usage = Usage(unneeded=unneeded[source.id])
        for folder in folders[source.id]:
            for path, size, modified in _files(root / folder):
                usage.files[path] = size
                key = path.relative_to(root).as_posix()
                owners = referenced.get(key) or stems.get(_SCALED.sub("", key))
                if owners is None:
                    if now - modified > TOO_YOUNG_SECONDS:
                        usage.leftovers += size
                        usage.leftover_files.append(path)
                    else:
                        usage.pictures += size
                    continue
                usage.shared = usage.shared or owners != {source.id}
                if key == source.storage_key:
                    usage.original += size
                else:
                    usage.pictures += size
        result[source.id] = usage
    return result


def total_of(usages) -> int:
    """Together, shared files counted once."""
    return sum({path: size for usage in usages for path, size in usage.files.items()}.values())


def remove_leftovers(session, source: SourceAsset) -> int:
    """Deletes what nothing refers to; returns the bytes freed."""
    usage = usage_of(session, [source])[source.id]
    if usage.unneeded:
        session.execute(delete(SourceDerivative).where(SourceDerivative.id.in_(usage.unneeded)))
    session.commit()
    freed = 0
    for path in usage.leftover_files:
        try:
            size = path.stat().st_size
            path.unlink()
            freed += size
        except OSError:
            log.exception("could not remove %s", path)
            continue
        # folders left empty, never above sources/<project>/<...>
        folder = path.parent
        while len(folder.relative_to(storage_root()).parts) > 3:
            try:
                folder.rmdir()
            except OSError:
                break
            folder = folder.parent
    return freed
