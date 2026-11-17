FROM python:3.12-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /uvx /usr/local/bin/

WORKDIR /app
COPY core/ core/
COPY api/ api/

WORKDIR /app/api
# No committed uv.lock yet (this sandbox has no `uv` to generate one) --
# resolves fresh for now; once a real dev machine runs `uv lock` here,
# switch this to `uv sync --frozen` for reproducible builds.
RUN uv sync --no-dev --python 3.12

ENV PATH="/app/api/.venv/bin:$PATH"

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && gunicorn -w 2 -b 0.0.0.0:8000 'seqcarto_api.app:create_app()'"]
