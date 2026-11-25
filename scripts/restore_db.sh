#!/usr/bin/env bash
set -euo pipefail

if [ $# -ne 1 ]; then
    echo "Usage: $0 <backup.dump>" >&2
    exit 1
fi

cd "$(dirname "$0")/.."
set -a
[ -f .env ] && . ./.env
set +a

DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"

echo "This replaces all data in database '$DB_NAME' with $1."
read -r -p "Type RESTORE to continue: " answer
if [ "$answer" != "RESTORE" ]; then
    echo "Cancelled." >&2
    exit 1
fi

PGPASSWORD="$DB_PASSWORD" pg_restore --clean --if-exists --no-owner \
    -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" "$1"

echo "Restored from $1. Run: manage.py migrate"
