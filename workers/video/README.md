# seqcarto-video-worker

Celery worker for the `video` source profile: probes an uploaded file,
detects scene cuts, and renders OM-images/stripe tiles, writing results
as `SourceDerivative`/`Suggestion` rows via `seqcarto_api.models` rather
than flat manifest files.

```
uv sync
uv run celery -A seqcarto_video.celery_app worker --loglevel INFO
```

Scene-detection defaults (`threshold=27.0`, `min_scene_len=15`) are the
values verified against the legacy app-video-score production pipeline,
not the `35.0`/`25` the original `src/seqcarto` prototype inherited from
an older, less-tuned experiment.
