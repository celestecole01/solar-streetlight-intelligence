# Architecture (Stage 0)

Modular monolith: FastAPI backend (`backend/app`), SQLite in WAL mode, React + TypeScript + Tailwind v4 frontend.
Backend binds to 127.0.0.1:8000, Vite to 127.0.0.1:5173 (proxying `/api`). No cloud, Docker, Redis or Celery.

## Layout
- `app/models/tables.py` - the sixteen core tables with CHECK constraints for provenance enums.
- `app/schemas/enums.py`, `provenance.py` - shared enums and the provenance contract.
- `app/database/session.py` - engine; every SQLite connection sets WAL, foreign_keys=ON, busy_timeout=5000.
- `app/core/` - capabilities (Stage 0); security, rate_limit, sse, audit are Stage 1/2 stubs.
- `migrations/` - Alembic with `render_as_batch=True`.

## Design decisions
- `streetlights.firmware_target_id` is a logical reference without a FK, to avoid a circular FK between `streetlights` and `firmware_versions` on SQLite. It will be validated in the service layer.
- Initial migration `0001` creates tables from model metadata; all later changes must be explicit revisions.
- `work_orders` has a CHECK so `verified_closed` requires a technician outcome.
- Ingestion idempotency key: UNIQUE `(streetlight_id, boot_id, sequence_no, data_source)`.
- Incidents default to `verification_status = inferred`: root causes stay probable until a technician confirms.

## Physical honesty
No SoC-from-voltage claims, no capacity-degradation claims from voltage trends, no PR/soiling value without irradiance and panel data. `energy_records.performance_ratio` and `soiling_index` are nullable for that reason.
