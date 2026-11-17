# seqcarto-api

Flask 3 API for Sequence Cartography: auth, projects, sources, sequences, analysis runs, SSE.

## Develop

```bash
uv sync
uv run alembic upgrade head
uv run flask --app seqcarto_api.app run
uv run pytest
```
