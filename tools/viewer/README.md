# Dataset viewer

Read-only local viewer over `data/derived/<village>/*.parquet` (see `docs/derived_schema.md`).

```
uv run --group viewer python tools/viewer/app.py [--village main-village] [--port 8765]
```

Open http://127.0.0.1:8765. Views: Sample (seeded random sessions, agent-days or memory updates; `r` = new seed), Session, Agent-day and Memory (size over time, rendered or diffed). Every record shows its table and id, with copy and raw-JSON buttons. If a table isn't ingested yet, the views that need it say so.

Tests: `uv run --group viewer --group dev pytest tools/viewer/tests` (synthetic fixture, no real data).
