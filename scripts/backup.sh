#!/bin/sh
# Back up the database to backups/finpilot-<UTC time>.dump (pg_dump custom format) and print the
# file name. The dump holds every account's data and password hashes: keep it private.
set -eu
cd "$(dirname "$0")/.."
mkdir -p backups
file="backups/finpilot-$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
  > "$file.partial"
mv "$file.partial" "$file"
echo "$file"
