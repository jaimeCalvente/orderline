#!/usr/bin/env bash
# Restore a backup into a folder and check it. Does NOT touch the live data.
#   deploy/backup/restore.sh latest /var/tmp/restore
#   deploy/backup/restore.sh 1a2b3c4d /var/tmp/restore        (a snapshot id from `restic snapshots`)
# To go live with it: drain, stop the app, copy orderline.db and users.db into the data directory, start the app
# (docs/operations.md, "Restore").
set -euo pipefail

: "${RESTIC_REPOSITORY:?set RESTIC_REPOSITORY in /etc/orderline/backup.env}"
: "${RESTIC_PASSWORD_FILE:?set RESTIC_PASSWORD_FILE in /etc/orderline/backup.env}"
PYTHON="${ORDERLINE_PYTHON:-/opt/orderline/.venv/bin/python}"
snapshot="${1:?usage: restore.sh <snapshot-id|latest> <target-folder>}"
target="${2:?usage: restore.sh <snapshot-id|latest> <target-folder>}"

mkdir -p "$target"
restic restore "$snapshot" --target "$target" --host orderline --tag orderline
# restic restores the folder with its original path below the target: find where the snapshot landed.
manifest="$(find "$target" -name MANIFEST.json | head -n 1)"
[ -n "$manifest" ] || { echo "no MANIFEST.json in the restored files" >&2; exit 1; }
folder="$(dirname "$manifest")"
"$PYTHON" -m orderline.backup verify "$folder" || { echo "the restored backup failed its check" >&2; exit 1; }
echo "restored into $folder and verified"
