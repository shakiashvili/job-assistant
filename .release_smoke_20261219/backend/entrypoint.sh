#!/usr/bin/env bash
set -euo pipefail

echo "Running Alembic database migrations..."
alembic upgrade head

WORKERS="${WEB_CONCURRENCY:-1}"
LIMIT_CONCURRENCY="${UVICORN_LIMIT_CONCURRENCY:-100}"

echo "Starting Uvicorn server (workers=${WORKERS}, limit_concurrency=${LIMIT_CONCURRENCY})..."
exec uvicorn app.main:app \
  --host "${HOST:-0.0.0.0}" \
  --port "${PORT:-8000}" \
  --workers "${WORKERS}" \
  --timeout-keep-alive 30 \
  --limit-concurrency "${LIMIT_CONCURRENCY}"
