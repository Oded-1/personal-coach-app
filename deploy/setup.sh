#!/usr/bin/env bash
# One-time setup of the Google Cloud VM. Run it ON THE VM, from the app folder:
#     bash deploy/setup.sh
# Safe to run again: every step checks whether it's already done.
#
# What it does (details in docs/server-setup.md):
#   1. timezone = Israel (the app's "today" and the 04:00 backup use the server's clock)
#   2. 1 GB swap (the e2-micro has 1 GB of memory; Claude Code needs a bit more headroom),
#      used only when memory is really short (swappiness 10)
#   3. uv (from PyPI, because GitHub isn't reachable without IPv4) + the app's packages
#   4. Claude Code
#   5. checks .env has the settings the server needs (prints names only, never values)
#   6. the app service + the daily backup timer, started now and on every boot
#   (https through `tailscale serve` is a one-time manual step: docs/server-setup.md, C6)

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
# swappiness 10 (Ubuntu's default is 60): only use swap when memory is really short. At 60 Linux
# moved the idle app to swap even with 500 MB free, and the first tap after a quiet hour took ~2 s.
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-coach.conf >/dev/null
sudo sysctl -q -p /etc/sysctl.d/99-coach.conf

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
if grep -q "^CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1$" .env; then
  echo "  ok      CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1"
else
  echo "  MISSING CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1"; missing=1
fi
# The app listens only on the server itself; `tailscale serve` (step C6 in the guide) brings
# https traffic from your devices to it. ALLOW_LAN=true would also open plain http on :8000.
grep -q '^ALLOW_LAN=true' .env && echo "  note    ALLOW_LAN=true: not needed with tailscale serve, delete it for one less open port"
grep -q '^INTERVALS_API_KEY=.' .env && echo "  ok      INTERVALS_API_KEY" || echo "  (optional) INTERVALS_API_KEY not set"
if [ "$missing" = 1 ]; then
  echo "Add the missing lines to .env (nano .env), then run this script again."
  exit 1
fi
chmod 600 .env                    # only your user can read the secrets

step "Services: app + daily backup"
bash deploy/install-units.sh
sudo systemctl start coach-backup.timer
sudo systemctl restart coach.service

step "Checking the app answers"
for _ in $(seq 1 30); do          # first start on the e2-micro can take ~30 s
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    echo "App is running. Next backup: $(systemctl list-timers coach-backup.timer --no-pager | sed -n 2p | awk '{print $1, $2, $3}')"
    name=$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || echo '<vm-name>')
    if tailscale serve status 2>/dev/null | grep -q 127.0.0.1:8000; then
      echo "Open it from your phone: https://$name"
    else
      echo "Last step: turn on https (docs/server-setup.md, step C6), then open https://$name"
    fi
    exit 0
  fi
  sleep 2
done
echo "The app didn't answer. See what went wrong: journalctl -u coach -n 50 --no-pager"
exit 1
