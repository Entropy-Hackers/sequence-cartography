"""The frame rate of films analysed before it was kept (2026-11-27): the
editor steps through a film frame by frame.

    python -m seqcarto_video.frame_rates [--dry-run]
"""

from __future__ import annotations

import sys

from sqlalchemy import select

from seqcarto_api.models import SourceAsset
from seqcarto_api.storage import resolve

from .omimage import video_fps


def main(dry_run: bool) -> None:
    from .tasks import _make_session

    session = _make_session()
    films = session.scalars(select(SourceAsset).where(SourceAsset.kind == "movie", SourceAsset.frame_rate.is_(None))).all()
    for source in films:
        path = resolve(source.storage_key) if source.storage_key else None
        try:
            fps = video_fps(path) if path is not None and path.exists() else None
        except ValueError:
            fps = None
        print(f"{fps or '-':>10} {source.original_filename}", flush=True)
        if fps and not dry_run:
            source.frame_rate = fps
            session.commit()


if __name__ == "__main__":
    main("--dry-run" in sys.argv[1:])
