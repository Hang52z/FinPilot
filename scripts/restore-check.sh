#!/bin/sh
# Prove a backup can be restored: load it into a scratch database next to the live one, compare
# the schema version and every table's row count with the live database, then drop the copy.
#   scripts/restore-check.sh [backups/finpilot-....dump]   (default: the newest backup)
# Counts differ when the live data changed after the backup; back up again and re-run.
set -eu
cd "$(dirname "$0")/.."
file=${1:-$(ls -t backups/*.dump 2>/dev/null | head -n 1)}
[ -n "$file" ] && [ -f "$file" ] || { echo "No backup found; run make backup first." >&2; exit 1; }
echo "Restoring $file"
docker compose cp "$file" db:/tmp/restore-check.dump >/dev/null
docker compose exec -T db sh -c '
set -eu
copy=finpilot_restore_check
q() { psql -U "$POSTGRES_USER" -d "$1" -v ON_ERROR_STOP=1 -Atc "$2"; }
cleanup() { dropdb -U "$POSTGRES_USER" --if-exists "$copy"; rm -f /tmp/restore-check.dump; }
trap cleanup EXIT
dropdb -U "$POSTGRES_USER" --if-exists "$copy"
createdb -U "$POSTGRES_USER" "$copy"
pg_restore -U "$POSTGRES_USER" -d "$copy" --no-owner --exit-on-error /tmp/restore-check.dump
status=0
live_version=$(q "$POSTGRES_DB" "SELECT version_num FROM alembic_version")
copy_version=$(q "$copy" "SELECT version_num FROM alembic_version")
echo "schema: live $live_version, restored $copy_version"
[ "$live_version" = "$copy_version" ] || status=1
tables=$(q "$copy" "SELECT tablename FROM pg_tables WHERE schemaname = '"'"'public'"'"' ORDER BY 1")
for t in $tables; do
  live=$(q "$POSTGRES_DB" "SELECT count(*) FROM \"$t\"")
  restored=$(q "$copy" "SELECT count(*) FROM \"$t\"")
  mark=ok; [ "$live" = "$restored" ] || { mark=DIFFERENT; status=1; }
  printf "%-24s %8s %8s  %s\n" "$t" "$live" "$restored" "$mark"
done
[ $status -eq 0 ] && echo "Restore check passed." || echo "Restore check FAILED."
exit $status
'
