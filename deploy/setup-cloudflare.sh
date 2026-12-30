#!/usr/bin/env bash
# Connect the app to https://<HOST> through a Cloudflare Tunnel. Runs ON THE VM. Two steps:
#   bash deploy/setup-cloudflare.sh install            install cloudflared (connects nothing)
#   bash deploy/setup-cloudflare.sh connect HOST TEAM AUD
# Between them: `cloudflared tunnel login`, and the Access login made in Cloudflare's
# dashboard (docs/server-setup.md, part E). TEAM and AUD come from there; neither is a secret.
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-}" in
install)
  sudo mkdir -p --mode=0755 /usr/share/keyrings
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
  echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared noble main' |
    sudo tee /etc/apt/sources.list.d/cloudflared.list >/dev/null
  sudo apt-get update -qq
  sudo apt-get -o DPkg::Lock::Timeout=300 install -y -qq cloudflared >/dev/null
  # Its own user, with no login and no access to the app's files.
  id cloudflared >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin cloudflared
  cloudflared --version
  ;;
connect)
  host="${2:?host}" team="${3:?team name}" aud="${4:?AUD tag}"
  [[ "$aud" =~ ^[0-9a-f]{64}$ ]] || { echo "The AUD tag should be 64 letters/digits (0-9, a-f)."; exit 1; }
  sudo install -d -m 750 -o root -g cloudflared /etc/cloudflared
  if ! sudo test -f /etc/cloudflared/tunnel.json; then
    creds="$(mktemp -u)"
    cloudflared tunnel create --credentials-file "$creds" coach
    sudo install -m 640 -o root -g cloudflared "$creds" /etc/cloudflared/tunnel.json
    rm -f "$creds"
  fi
  tunnel="$(sudo python3 -c 'import json; print(json.load(open("/etc/cloudflared/tunnel.json"))["TunnelID"])')"
  sed -e "s|__TUNNEL__|$tunnel|" -e "s|__HOST__|$host|" -e "s|__TEAM__|$team|" -e "s|__AUD__|$aud|" \
    deploy/cloudflared.yml | sudo tee /etc/cloudflared/config.yml >/dev/null
  sudo cloudflared --config /etc/cloudflared/config.yml tunnel ingress validate
  sudo cp deploy/coach-tunnel.service /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable --quiet coach-tunnel
  sudo systemctl restart coach-tunnel
  cloudflared tunnel route dns "$tunnel" "$host"     # last: the name only works once the lock is on
  systemctl is-active coach-tunnel
  ;;
*) echo "Usage: setup-cloudflare.sh install | connect HOST TEAM AUD"; exit 1 ;;
esac
