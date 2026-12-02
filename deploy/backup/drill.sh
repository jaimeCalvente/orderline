#!/usr/bin/env bash
# The restore drill: restore the latest backup into a temporary folder, check it, check the repository, and fail loudly
# if the backup is old or broken. Run monthly by orderline-drill.timer; run it by hand after changing anything backup-related.
set -euo pipefail

: "${RESTIC_REPOSITORY:?set RESTIC_REPOSITORY in /etc/orderline/backup.env}"
: "${RESTIC_PASSWORD_FILE:?set RESTIC_PASSWORD_FILE in /etc/orderline/backup.env}"
DATA="${ORDERLINE_DATA_DIR:-/var/lib/orderline}"
PYTHON="${ORDERLINE_PYTHON:-/opt/orderline/.venv/bin/python}"
MAX_AGE_HOURS="${DRILL_MAX_AGE_HOURS:-36}"

work="$(mktemp -d -p "${ORDERLINE_BACKUP_TMP:-/var/tmp}" orderline-drill.XXXXXX)"
trap 'rm -rf "$work"' EXIT

restic restore latest --target "$work" --host orderline --tag orderline
manifest="$(find "$work" -name MANIFEST.json | head -n 1)"   # restic keeps the original path below the target
[ -n "$manifest" ] || { echo "no MANIFEST.json in the restored backup" >&2; exit 1; }
folder="$(dirname "$manifest")"
report="$("$PYTHON" -m orderline.backup verify "$folder")" || { echo "$report" >&2; echo "the restored backup failed its check" >&2; exit 1; }
echo "$report"

# How old is the backup we just restored?
"$PYTHON" - "$folder" "$MAX_AGE_HOURS" <<'PY'
import json, sys
from datetime import UTC, datetime
manifest = json.load(open(f"{sys.argv[1]}/MANIFEST.json"))
age = (datetime.now(UTC) - datetime.fromisoformat(manifest["taken_at"])).total_seconds() / 3600
print(f"the restored backup is {age:.1f} hours old")
sys.exit(0 if age <= float(sys.argv[2]) else 1)
PY

restic check --read-data-subset=5%
"$PYTHON" -m orderline.backup --data-dir "$DATA" mark-ok drill
echo "restore drill passed: $(date -Is)"
