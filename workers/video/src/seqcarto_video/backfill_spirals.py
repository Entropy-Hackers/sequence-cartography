"""Renders the spiral preview for sources analysed before it existed (or
with an older geometry), from the stripe tiles they already have -- no
re-analysis. Only adds: older icons stay until a re-analysis.

    python -m seqcarto_video.backfill_spirals [--dry-run]
"""

from __future__ import annotations

import sys

from sqlalchemy import select

from seqcarto_api.models import DerivativeKind, SourceAsset, SourceDerivative, SourceStatus
from seqcarto_api.storage import resolve, storage_root

from .icon import GEOMETRY, write_spiral
from .tasks import _make_session


def main(dry_run: bool) -> None:
    session = _make_session()
    for source in session.scalars(select(SourceAsset).where(SourceAsset.status == SourceStatus.READY)):
        name = f"{source.original_filename} ({source.id})"
        if any(d.kind == DerivativeKind.ICON and d.extra.get("geometry") == GEOMETRY for d in source.derivatives):
            print("has one  ", name)
            continue
        stripes = sorted(
            (d for d in source.derivatives if d.kind == DerivativeKind.STRIPE_TILE), key=lambda d: d.extra["tile_index"]
        )
        paths = [resolve(d.storage_key) for d in stripes]
        if not paths or not all(p.exists() for p in paths):
            print("no tiles ", name)
            continue
        if dry_run:
            print("would add", name, f"{len(paths)} tiles")
            continue
        out = write_spiral(paths, paths[0].parent.parent / "spiral.webp")
        session.add(
            SourceDerivative(
                source_id=source.id,
                kind=DerivativeKind.ICON,
                storage_key=out.relative_to(storage_root()).as_posix(),
                extra={"geometry": GEOMETRY},
            )
        )
        session.commit()
        print("added    ", name, f"{out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main("--dry-run" in sys.argv[1:])
