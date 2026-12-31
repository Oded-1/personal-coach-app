#!/usr/bin/env bash
# The friends-and-family version (branch `accounts`), from the Mac. It can't touch the real app:
# other folder, other Linux user, other port. update.sh is still the only thing that ships that.
#   bash deploy/beta.sh update                ship the latest commit (first time: installs everything)
#   bash deploy/beta.sh connect AUD EMAIL NAME    after making the login in Cloudflare
#   bash deploy/beta.sh key GEMINI_API_KEY    store a secret on the server (typed hidden, never shown)
#   bash deploy/beta.sh import EMAIL FILE     put a backup of the real app in somebody's account
#   bash deploy/beta.sh people                who has an account
#   bash deploy/beta.sh foods                 (re)load the shared food table
#   bash deploy/beta.sh logs
set -euo pipefail
SERVER=coach-vm HOST=coachbeta.oded.app TEAM=rough-shape-598e
cd "$(dirname "$0")/.."
step() { printf '\n==> %s\n' "$1"; }
remote() { ssh "$SERVER" "bash /tmp/coach-beta-deploy/server.sh $(printf '%q ' "$@")"; }
send_scripts() { ssh "$SERVER" 'mkdir -p -m 700 /tmp/coach-beta-deploy' && scp -q deploy/beta/* "$SERVER:/tmp/coach-beta-deploy/"; }

case "${1:-}" in
update)
  step "Checking git"
  [ "$(git branch --show-current)" = accounts ] || { echo "The beta runs the accounts branch. You're on $(git branch --show-current)."; exit 1; }
  [ -z "$(git status --porcelain)" ] || { echo "Commit first:"; git status --short; exit 1; }
  behind=$(git rev-list --count accounts..main)
  [ "$behind" = 0 ] || echo "Reminder: main has $behind commit(s) the beta doesn't. Merge them soon: git merge main"
  step "Running the tests"
  uv run pytest -q || { echo "Tests failed. Nothing was sent."; exit 1; }
  step "Installing the beta's user and services"
  send_scripts
  remote install "$(ssh "$SERVER" "grep '^BACKUP_BUCKET=' coach-app/.env | cut -d= -f2-")"
  if ssh "$SERVER" 'systemctl is-active --quiet coach-beta'; then
    step "Backing up the beta first"
    remote run app.backup run --reason before-update
  fi
  step "Sending the code"
  # Only what's committed. It lands in a new folder first, then the folders swap: never half an update.
  git archive --format=tar.gz HEAD | ssh "$SERVER" 'bash /tmp/coach-beta-deploy/server.sh receive'
  step "Starting it"
  remote start || { echo "To go back to the version before: ssh $SERVER 'bash /tmp/coach-beta-deploy/server.sh back'"; exit 1; }
  ;;
foods) send_scripts; remote foods ;;
connect) send_scripts; remote connect "$HOST" "$TEAM" "${2:?AUD tag}" "${3:?your email}" "${4:?your first name}"; echo "Then open https://$HOST" ;;
key)
  read -rsp "Paste ${2:?name}, then Enter (it stays hidden): " value; echo
  send_scripts; printf '%s\n' "$value" | remote key "$2" ;;
import)
  send_scripts
  ssh "$SERVER" 'sudo -u coachbeta tee /srv/coach-beta/data/import.db.gz >/dev/null' < "${3:?backup file}"
  ssh "$SERVER" 'sudo systemctl stop coach-beta'          # nobody writes while the file is swapped
  remote run app.accounts import-db "${2:?email}" /srv/coach-beta/data/import.db.gz || true
  ssh "$SERVER" 'sudo systemctl start coach-beta'
  ssh "$SERVER" 'sudo rm -f /srv/coach-beta/data/import.db.gz' ;;
people) send_scripts; remote run app.accounts list ;;
logs) ssh "$SERVER" 'journalctl -u coach-beta -n 80 --no-pager' ;;
*) sed -n '4,10p' "$0"; exit 1 ;;
esac
