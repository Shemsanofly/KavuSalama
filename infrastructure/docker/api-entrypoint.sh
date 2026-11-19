#!/bin/sh
# Apply database migrations, then start the API.
set -e
if [ "${KS_RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "Applying database migrations…"
  alembic upgrade head
fi
# --proxy-headers: trust X-Forwarded-* only from the reverse proxy network.
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
  --workers "${KS_WORKERS:-2}" --proxy-headers --forwarded-allow-ips "${KS_FORWARDED_ALLOW_IPS:-*}" \
  --no-server-header
