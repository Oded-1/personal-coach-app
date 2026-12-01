#!/usr/bin/env bash
# Ship the latest committed code to the server. Run it on the MAC:
#     bash deploy/update.sh
# It stops BEFORE touching the server if anything is uncommitted or a test fails,
# and backs the server up before changing anything there.

set -euo pipefail   # -e: stop at the first failed command  -u: unset variable = error
                    # -o pipefail: a failure inside "a | b" counts as a failure too

SERVER=coach-vm                 # the name from ~/.ssh/config
COPIES="$HOME/CoachBackups"     # bonus: a copy of the newest backup lands here on the Mac

cd "$(dirname "$0")/.."         # go to the project folder, wherever the script was started from
step() { printf '\n==> %s\n' "$1"; }

# Run one command ON THE SERVER, inside the app folder, with uv on the PATH.
# The command string is two pieces glued together:
#   '...' single quotes: sent as-is, so $HOME and $PATH are filled in on the SERVER
#   "$1"  the command we pass in
on_server() {
  ssh "$SERVER" 'cd coach-app && export PATH="$HOME/.local/bin:$PATH" UV_PYTHON_DOWNLOADS=never && '"$1"
}

# --- 1. checks on the Mac (nothing has touched the server yet) ---------------------------

step "Checking git"
if [ "$(git branch --show-current)" != "main" ]; then
  echo "You're not on main. The server runs main, so switch first: git switch main"
  exit 1
fi
if [ -n "$(git status --porcelain)" ]; then
  echo "You have uncommitted changes. Commit (or stash) them first:"
  git status --short
  exit 1
fi
echo "Shipping: $(git log -1 --oneline)"

step "Running the tests"
if ! uv run pytest -q; then
  echo "Tests failed. Nothing was sent to the server."
  exit 1
fi

# --- 2. on the server ----------------------------------------------------------------------

step "Backing up the server first"
# The backup command exits with an error if it fails, so -e stops here: no backup, no update.
on_server 'uv run --no-dev python -m app.backup run --reason before-update'

step "Sending the code"
prev=$(on_server 'git rev-parse --short HEAD')     # what the server runs now, for a rollback
git push vm main

step "Installing packages + service files, restarting the app"
on_server 'uv sync --no-dev && bash deploy/install-units.sh && sudo systemctl restart coach'

step "Checking the app answers"
# The loop runs on the server (single quotes again). It tries for up to 60 s,
# because a start on the e2-micro can be slow.
if on_server 'for i in $(seq 1 30); do
                curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1 && exit 0
                sleep 2
              done
              exit 1'; then
  echo "App is running the new code."
else
  echo "The app didn't come back. Last log lines:"
  on_server 'journalctl -u coach -n 30 --no-pager' || true
  echo
  echo "Your data is safe: a backup was made just before this update."
  echo "To go back to the code that worked ($prev), run:"
  echo "  ssh $SERVER 'cd coach-app && git reset --hard $prev && sudo systemctl restart coach'"
  echo "(Then fix the bug on your Mac, commit, and run this script again.)"
  exit 1
fi

# --- 3. bonus: a copy of the backup on the Mac ----------------------------------------------

step "Copying the newest backup to $COPIES"
mkdir -p "$COPIES"
newest=$(on_server 'ls -t data/backups/*.db.gz | head -1')   # e.g. data/backups/coach-...db.gz
scp -q "$SERVER:coach-app/$newest" "$COPIES/"                 # the path is inside coach-app
echo "Saved $(basename "$newest")"

step "Done"
