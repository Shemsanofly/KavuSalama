#!/usr/bin/env bash
# Local development without Docker: API on :8000, web on :3000 (PostgreSQL must be running).
set -euo pipefail
cd "$(dirname "$0")/.."
(cd services/api && [ -d .venv ] || (uv venv .venv && uv pip install -r pyproject.toml --group dev))
(cd services/api && .venv/bin/alembic upgrade head)
(cd services/api && .venv/bin/uvicorn app.main:app --reload --port 8000) &
API_PID=$!
trap 'kill $API_PID' EXIT
cd apps/web && pnpm install && pnpm dev
