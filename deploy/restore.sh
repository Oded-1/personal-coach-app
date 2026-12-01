#!/usr/bin/env bash
# Put a backup back. Run ON THE VM from the app folder:
#     bash deploy/restore.sh                        # lists the backups in the bucket
#     bash deploy/restore.sh coach-2026-12-01-0400.db.gz
# It checks the backup first, keeps your current database next to it
# (data/coach.db.before-restore-...), so even a restore can be undone.

set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH" UV_PYTHON_DOWNLOADS=never

if [ $# -eq 0 ]; then
  uv run --no-dev python -m app.backup list
  echo "Pick a .db.gz name from the list: bash deploy/restore.sh <name>"
  exit 0
fi

name="$1"
file="data/backups/$name"
if [ ! -f "$file" ]; then
  uv run --no-dev python -m app.backup fetch "$name"
fi
uv run --no-dev python -m app.backup check "$file"

sudo systemctl stop coach.service
uv run --no-dev python -m app.backup restore "$file"
sudo systemctl start coach.service
echo "Done. The app is running again with the restored data."
