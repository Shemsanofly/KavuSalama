#!/bin/sh
# Daily PostgreSQL backup (custom format) with retention. Used by the `backup` service in
# docker-compose.prod.yml; can also be run manually. Copy backups off the ECS instance
# (e.g. to Huawei Cloud OBS with obsutil) for disaster recovery.
set -eu
HOST="${PGHOST:-db}"; DB="${PGDATABASE:-kavusalama}"; USER="${PGUSER:-kavusalama}"
OUT="/backups/kavusalama-$(date -u +%Y%m%dT%H%M%SZ).dump"
pg_dump -h "$HOST" -U "$USER" -d "$DB" -Fc -f "$OUT"
echo "backup written: $OUT"
find /backups -name 'kavusalama-*.dump' -mtime +"${BACKUP_KEEP_DAYS:-14}" -delete
