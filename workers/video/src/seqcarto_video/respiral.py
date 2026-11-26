"""Every raw sequence's spiral by its length (docs/konzept-sequenzarten.md):
the same radius, as many windings as its kind gives its length. From a
film's stripe tiles, or -- for a raw sequence whose strip was not kept --
from its earlier spiral, unwound and wound anew. Only adds a picture; the
older one stays.

    python -m seqcarto_video.respiral [--dry-run]
"""

from __future__ import annotations

import sys

import cv2
from seqcarto_core.kinds import BY_ID, spiral_turns
from sqlalchemy import select

from seqcarto_api.models import DerivativeKind, SourceAsset, SourceDerivative, SourceStatus
from seqcarto_api.storage import resolve, storage_root

from .icon import GEOMETRY, geometry_for, render_spiral, unwind, wind, write_picture


def wanted(source: SourceAsset) -> dict:
    return geometry_for(spiral_turns(BY_ID.get(source.kind) or BY_ID["movie"], source.length or 1))


def respiral(session, source: SourceAsset, dry_run: bool = False) -> str:
    """What was done, in a word."""
    if source.status != SourceStatus.READY or not source.length:
        return "not ready"
    g = wanted(source)
    icons = [d for d in source.derivatives if d.kind == DerivativeKind.ICON]
    if any(d.extra.get("geometry") == g for d in icons):
        return "has one"
    stripes = sorted((d for d in source.derivatives if d.kind == DerivativeKind.STRIPE_TILE), key=lambda d: d.extra["tile_index"])
    paths = [resolve(d.storage_key) for d in stripes]
    old = next((d for d in icons if d.extra.get("geometry") == GEOMETRY and resolve(d.storage_key).exists()), None)
    if paths and all(p.exists() for p in paths):
        make = lambda: render_spiral(paths, g)  # noqa: E731
        folder = paths[0].parent.parent
    elif old is not None:
        make = lambda: wind(unwind(cv2.imread(str(resolve(old.storage_key)), cv2.IMREAD_UNCHANGED), GEOMETRY), g)  # noqa: E731
        folder = resolve(old.storage_key).parent
    else:
        return "nothing to wind"
    if dry_run:
        return "would wind"
    out = write_picture(make(), folder / f"spiral-{g['turns']:g}.webp")
    # one spiral by length at a time: an earlier one (another rule, another length) goes
    for d in icons:
        if d.extra.get("geometry", {}).get("by_length"):
            path = resolve(d.storage_key)
            session.delete(d)
            if path != out and path.exists():
                path.unlink()
    session.add(SourceDerivative(source_id=source.id, kind=DerivativeKind.ICON, storage_key=out.relative_to(storage_root()).as_posix(), extra={"geometry": g}))
    return f"wound, {g['turns']:g} windings"


def main(dry_run: bool) -> None:
    from .tasks import _make_session

    session = _make_session()
    for source in session.scalars(select(SourceAsset).where(SourceAsset.status == SourceStatus.READY)):
        print(f"{respiral(session, source, dry_run):24} {source.original_filename}", flush=True)
        if not dry_run:
            session.commit()


if __name__ == "__main__":
    main("--dry-run" in sys.argv[1:])
