#!/usr/bin/env bash
# One-time setup of the Google Cloud VM. Run it ON THE VM, from the app folder:
#     bash deploy/setup.sh
# Safe to run again: every step checks whether it's already done.
#
# What it does (details in docs/server-setup.md):
#   1. timezone = Israel (the app's "today" and the 04:00 backup use the server's clock)
#   2. 1 GB swap (the e2-micro has 1 GB of memory; Claude Code needs a bit more headroom)
#   3. uv (from PyPI, because GitHub isn't reachable without IPv4) + the app's packages
#   4. Claude Code
#   5. checks .env has the settings the server needs (prints names only, never values)
#   6. the app service + the daily backup timer, started now and on every boot

set -euo pipefail                 # stop at the first error, unset variable or failed pipe

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP_DIR"
step() { printf '\n==> %s\n' "$1"; }

step "Timezone: Asia/Jerusalem"
sudo timedatectl set-timezone Asia/Jerusalem

step "Swap (1 GB)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 1G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
swapon --show

step "System packages"
sudo apt-get update -qq
sudo apt-get install -y -qq git curl pipx sqlite3 >/dev/null

step "uv + the app's Python packages"
export PATH="$HOME/.local/bin:$PATH" UV_PYTHON_DOWNLOADS=never
command -v uv >/dev/null || pipx install uv
uv sync --no-dev

step "Claude Code"
if ! command -v claude >/dev/null; then
  curl -fsSL https://claude.ai/install.sh | bash
fi
claude --version

step "Checking .env (names only)"
if [ ! -f .env ]; then
  echo "No .env yet. Copy it from your Mac first (docs/server-setup.md, step C3)."
  exit 1
fi
missing=0
for name in GARMIN_API_KEY BACKUP_BUCKET CLAUDE_CODE_OAUTH_TOKEN; do
  if grep -q "^${name}=." .env; then echo "  ok      $name"; else echo "  MISSING $name"; missing=1; fi
done
for line in ALLOW_LAN=true CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1; do
  if grep -q "^${line}$" .env; then echo "  ok      $line"; else echo "  MISSING $line"; missing=1; fi
done
grep -q '^INTERVALS_API_KEY=.' .env && echo "  ok      INTERVALS_API_KEY" || echo "  (optional) INTERVALS_API_KEY not set"
if [ "$missing" = 1 ]; then
  echo "Add the missing lines to .env (nano .env), then run this script again."
  exit 1
fi
chmod 600 .env                    # only your user can read the secrets

step "Services: app + daily backup"
for unit in coach.service coach-backup.service coach-backup.timer; do
  sed -e "s|__USER__|$USER|g" -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__HOME__|$HOME|g" \
    "deploy/$unit" | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --now coach.service coach-backup.timer
sudo systemctl restart coach.service

step "Checking the app answers"
for _ in $(seq 1 30); do          # first start on the e2-micro can take ~30 s
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    echo "App is running. Next backup: $(systemctl list-timers coach-backup.timer --no-pager | sed -n 2p | awk '{print $1, $2, $3}')"
    echo "Open it from your phone: http://$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || echo '<vm-name>'):8000"
    exit 0
  fi
  sleep 2
done
echo "The app didn't answer. See what went wrong: journalctl -u coach -n 50 --no-pager"
exit 1
