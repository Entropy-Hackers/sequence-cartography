from __future__ import annotations

import os

from celery import Celery

celery_app = Celery(
    "seqcarto_video",
    broker=os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    backend=os.environ.get("CELERY_RESULT_BACKEND", "redis://localhost:6379/1"),
    include=["seqcarto_video.tasks"],
)
celery_app.conf.task_track_started = True
