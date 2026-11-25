#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
set -a
[ -f .env ] && . ./.env
set +a

BACKUP_DIR="${BACKUP_DIR:-/var/backups/autoparts}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"

mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/${DB_NAME}_$(date -u +%Y%m%d%H%M%S).dump"

PGPASSWORD="$DB_PASSWORD" pg_dump --format=custom --no-owner \
    -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -f "$file" "$DB_NAME"

find "$BACKUP_DIR" -name "${DB_NAME}_*.dump" -mtime +"$RETENTION_DAYS" -delete

echo "$file"
