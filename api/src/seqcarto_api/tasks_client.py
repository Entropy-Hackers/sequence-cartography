"""Enqueues video-analysis tasks without depending on the worker's own
package (scenedetect, opencv, ...) -- the API only ever needs to name a
task and hand it two ids."""

from __future__ import annotations

import os

from celery import Celery

_celery = Celery("seqcarto_api_client", broker=os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0"))


def enqueue_video_analysis(source_id: str, analysis_run_id: str) -> None:
    _celery.send_task("seqcarto_video.analyze_source", args=[source_id, analysis_run_id])


def enqueue_clip_render(analysis_run_id: str) -> None:
    _celery.send_task("seqcarto_video.render_clips", args=[analysis_run_id])


def enqueue_respiral(source_id: str) -> None:
    """The raw sequence's spiral by its length (workers/video respiral.py)."""
    _celery.send_task("seqcarto_video.respiral", args=[source_id])
