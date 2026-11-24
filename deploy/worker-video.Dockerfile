FROM python:3.12-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /uvx /usr/local/bin/

# a place every user can read: the dev containers don't run as root
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python

WORKDIR /app
COPY core/ core/
COPY api/ api/
COPY workers/video/ workers/video/

WORKDIR /app/workers/video
# See api.Dockerfile for why this isn't --frozen yet.
RUN uv sync --no-dev --python 3.12

ENV PATH="/app/workers/video/.venv/bin:$PATH"

CMD ["celery", "-A", "seqcarto_video.celery_app", "worker", "--loglevel=INFO"]
