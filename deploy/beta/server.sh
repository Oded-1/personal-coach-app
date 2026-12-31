#!/usr/bin/env bash
# The beta's side of the server. deploy/beta.sh (on the Mac) copies this over and runs it:
#   server.sh install BUCKET        user, folders, services (safe to run again)
#   server.sh receive | back        put new code in place | the version before
#   server.sh start                 packages, restart, health check
#   server.sh connect HOST TEAM AUD EMAIL NAME    login settings + the address
#   server.sh key NAME              store a secret, read from stdin
#   server.sh run MODULE ARGS…      e.g. run app.accounts list
# It never writes in ~/coach-app, where the real app lives.
set -euo pipefail
B=/srv/coach-beta
asbeta() { sudo -u coachbeta env HOME=$B PATH=$B/.local/bin:/usr/bin:/bin UV_PYTHON_DOWNLOADS=never "$@"; }

set_env() {     # set_env NAME VALUE: replace or add one line in the beta's .env
  local tmp; tmp=$(sudo mktemp $B/.env.XXXX)
  sudo grep -v "^$1=" $B/.env | sudo tee "$tmp" >/dev/null || true
  printf '%s=%s\n' "$1" "$2" | sudo tee -a "$tmp" >/dev/null
  sudo chown coachbeta:coachbeta "$tmp"; sudo chmod 600 "$tmp"; sudo mv "$tmp" $B/.env
}

case "${1:-}" in
install)
  bucket="${2:-}"
  id coachbeta >/dev/null 2>&1 || sudo useradd --system --home-dir $B --shell /usr/sbin/nologin coachbeta
  sudo install -d -m 750 -o coachbeta -g coachbeta $B $B/app $B/data
  if ! sudo test -f $B/.env; then
    printf 'ACCOUNTS=true\nACCOUNTS_DIR=%s/data\nPORT=8001\nALLOW_LAN=false\n' $B | sudo install -m 600 -o coachbeta -g coachbeta /dev/stdin $B/.env
  fi
  sudo test -x $B/.local/bin/uv || (cd / && asbeta pipx install uv)
  here="$(cd "$(dirname "$0")" && pwd)"
  sudo install -d -m 755 /usr/local/lib/coach-beta
  sudo install -m 755 -o root -g root "$here/upload.sh" /usr/local/lib/coach-beta/upload.sh
  if [ -n "$bucket" ]; then printf 'BACKUP_BUCKET=%s\n' "$bucket" | sudo install -m 600 /dev/stdin /etc/coach-beta-upload.env; fi
  for unit in "$here"/coach-beta*.service "$here"/coach-beta*.timer; do sudo install -m 644 "$unit" /etc/systemd/system/; done
  sudo systemctl daemon-reload
  sudo systemctl enable --quiet coach-beta coach-beta-backup.timer coach-beta-notify.timer
  ;;
receive)       # the new code, as an archive on stdin; the version before stays in app.old
  asbeta rm -rf $B/app.new
  asbeta mkdir -m 750 $B/app.new
  asbeta tar -xz -C $B/app.new
  sudo test -f $B/app.new/app/main.py || { echo "The code didn't arrive in one piece. Nothing changed."; exit 1; }
  if sudo test -d $B/app/.venv; then asbeta mv $B/app/.venv $B/app.new/.venv; fi       # packages move along
  asbeta rm -rf $B/app.old
  asbeta mv $B/app $B/app.old
  asbeta mv $B/app.new $B/app
  ;;
back)
  asbeta mv $B/app $B/app.bad
  asbeta mv $B/app.old $B/app
  asbeta mv $B/app.bad $B/app.old
  if sudo test -d $B/app.old/.venv; then asbeta mv $B/app.old/.venv $B/app/.venv; fi
  exec bash "$0" start
  ;;
start)
  (cd / && asbeta uv sync --quiet --no-dev --directory $B/app)
  sudo systemctl restart coach-beta
  sudo systemctl start coach-beta-backup.timer coach-beta-notify.timer
  for _ in $(seq 1 30); do
    curl -fsS http://127.0.0.1:8001/api/health >/dev/null 2>&1 && { echo "The beta is running."; exit 0; }
    sleep 2
  done
  echo "The beta didn't come up:"; journalctl -u coach-beta -n 30 --no-pager; exit 1
  ;;
connect)
  host="${2:?host}" team="${3:?team}" aud="${4:?AUD}" email="${5:?email}" name="${6:?name}"
  [[ "$aud" =~ ^[0-9a-f]{64}$ ]] || { echo "The AUD tag should be 64 letters/digits (0-9, a-f)."; exit 1; }
  [[ "$host" =~ ^[a-z0-9.-]+$ && "$team" =~ ^[a-z0-9-]+$ && "$email" =~ ^[^[:space:]@]+@[^[:space:]@]+$ ]] || { echo "Check the address, team and email."; exit 1; }
  # The beta's part of the tunnel, checked before anything changes. The real app's part isn't touched.
  new=$(mktemp)
  sudo cat /etc/cloudflared/config.yml | python3 "$(dirname "$0")/tunnel.py" "$host" "$team" "$aud" > "$new"
  cloudflared --config "$new" tunnel ingress validate
  set_env CF_ACCESS_TEAM "$team"; set_env CF_ACCESS_AUD "$aud"; set_env OWNER_EMAIL "$email"; set_env OWNER_NAME "$name"; set_env PUBLIC_URL "https://$host"
  sudo systemctl restart coach-beta
  sudo cp -p /etc/cloudflared/config.yml /etc/cloudflared/config.yml.before-beta
  sudo install -m 644 "$new" /etc/cloudflared/config.yml; rm -f "$new"
  sudo systemctl restart coach-tunnel
  sleep 4
  if ! systemctl is-active --quiet coach-tunnel; then
    sudo cp -p /etc/cloudflared/config.yml.before-beta /etc/cloudflared/config.yml; sudo systemctl restart coach-tunnel
    echo "The tunnel didn't like it. The old settings are back."; exit 1
  fi
  tunnel=$(sudo python3 -c 'import json; print(json.load(open("/etc/cloudflared/tunnel.json"))["TunnelID"])')
  # Last: the address, so it only works once the lock is on. This server has no key that may
  # change the domain (deleted on purpose), so that's one record by hand.
  echo "The lock is on. Now add the address in Cloudflare: oded.app → DNS → Records → Add record"
  echo "  Type CNAME · Name ${host%%.*} · Target $tunnel.cfargotunnel.com · Proxied (orange cloud)"
  ;;
key)
  [[ "${2:-}" =~ ^[A-Z_]+$ ]] || { echo "Which setting?"; exit 1; }
  IFS= read -r value; [ -n "$value" ] || { echo "Nothing entered."; exit 1; }
  set_env "$2" "$value"
  sudo systemctl restart coach-beta
  echo "Saved $2."
  ;;
foods)
  # Israel's food table (public data) out of the real app's database: opened read-only, and
  # nothing personal is copied (only rows from Tzameret).
  t=$(mktemp -d)
  python3 - "$HOME/coach-app/data/coach.db" "$t/foods.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
dst.execute(src.execute("SELECT sql FROM sqlite_master WHERE name = 'foods'").fetchone()[0])
rows = src.execute("SELECT * FROM foods WHERE source = 'tzameret'").fetchall()
if rows:
    dst.executemany(f"INSERT INTO foods VALUES ({','.join('?' * len(rows[0]))})", rows)
dst.commit()
PY
  sudo install -m 600 -o coachbeta -g coachbeta "$t/foods.db" $B/data/foods-in.db
  rm -rf "$t"
  bash "$0" run app.accounts foods-from $B/data/foods-in.db
  sudo rm -f $B/data/foods-in.db
  ;;
run)
  shift
  sudo systemd-run --quiet --pipe --wait --collect -p User=coachbeta -p WorkingDirectory=$B/app -p EnvironmentFile=$B/.env \
    -p UMask=0077 -p IPAddressDeny=169.254.169.254 $B/app/.venv/bin/python -m "$@"
  ;;
*) echo "Usage: server.sh install | start | connect | key | foods | run"; exit 1 ;;
esac
