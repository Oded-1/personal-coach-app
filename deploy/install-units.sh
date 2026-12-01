#!/usr/bin/env bash
# Install the systemd unit files (app service, daily backup, notifications) from deploy/ into systemd.
# Runs ON THE VM. setup.sh uses it once; update.sh runs it on every update, so a change to
# coach.service or the backup timer actually reaches systemd (copying the repo alone doesn't).
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
for unit in coach.service coach-backup.service coach-backup.timer coach-notify.service coach-notify.timer; do
  # Fill in this machine's user and folders (the files in git have placeholders).
  sed -e "s|__USER__|$USER|g" -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__HOME__|$HOME|g" \
    "$APP_DIR/deploy/$unit" | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload          # make systemd re-read the files
sudo systemctl enable --quiet coach.service
sudo systemctl enable --now --quiet coach-backup.timer coach-notify.timer   # timers: on now and at boot
