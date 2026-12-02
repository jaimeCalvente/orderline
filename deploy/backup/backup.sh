#!/usr/bin/env bash
# Nightly backup: a consistent snapshot of the SQLite databases, encrypted by restic, to EU storage.
# Needs RESTIC_REPOSITORY and RESTIC_PASSWORD_FILE (see backup.env.example). Run by orderline-backup.timer.
set -euo pipefail

: "${RESTIC_REPOSITORY:?set RESTIC_REPOSITORY in /etc/orderline/backup.env}"
: "${RESTIC_PASSWORD_FILE:?set RESTIC_PASSWORD_FILE in /etc/orderline/backup.env}"
DATA="${ORDERLINE_DATA_DIR:-/var/lib/orderline}"
PYTHON="${ORDERLINE_PYTHON:-/opt/orderline/.venv/bin/python}"
KEEP="${BACKUP_KEEP_WITHIN:-14d}"

work="$(mktemp -d -p "${ORDERLINE_BACKUP_TMP:-/var/tmp}" orderline-backup.XXXXXX)"
trap 'rm -rf "$work"' EXIT

"$PYTHON" -m orderline.backup --data-dir "$DATA" snapshot "$work"
restic snapshots >/dev/null 2>&1 || restic init
(cd "$work" && restic backup . --host orderline --tag orderline)
restic forget --host orderline --tag orderline --keep-within "$KEEP" --prune
"$PYTHON" -m orderline.backup --data-dir "$DATA" mark-ok backup
echo "backup done: $(date -Is)"
