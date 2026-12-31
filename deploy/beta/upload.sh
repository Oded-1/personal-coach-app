#!/usr/bin/env bash
# Copy new backup files of the beta to Cloud Storage, under coach-beta-backups/. Runs as root
# from a root-owned copy (/usr/local/lib/coach-beta), so the beta can't change what it does.
# The bucket deletes files after 30 days by itself; same bucket and free tier as the real app.
set -euo pipefail
: "${BACKUP_BUCKET:?}"
DATA=/srv/coach-beta/data
DONE="${STATE_DIRECTORY:-/var/lib/coach-beta-upload}/sent"
touch "$DONE"
token=$(curl -fsS -m 10 -H 'Metadata-Flavor: Google' \
  http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')
n=0
# Real files only (-type f, no symlinks), and only names our own backups have.
while IFS= read -r file; do
  rel="${file#"$DATA"/}"
  [[ "$rel" =~ ^(users/[0-9a-f]{16}/)?backups/coach-[A-Za-z0-9-]+\.db\.gz$ ]] || continue
  grep -qxF "$rel" "$DONE" && continue
  name=$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote("coach-beta-backups/" + sys.argv[1], safe=""))' "$rel")
  printf 'header = "Authorization: Bearer %s"\n' "$token" |          # stdin, so it isn't in the process list
    curl -fsS -m 120 -K - -X POST --data-binary "@$file" -H 'Content-Type: application/gzip' -o /dev/null \
      "https://storage.googleapis.com/upload/storage/v1/b/$BACKUP_BUCKET/o?uploadType=media&name=$name"
  echo "$rel" >> "$DONE"
  n=$((n + 1))
done < <(find "$DATA" -type f -name 'coach-*.db.gz' | sort)
echo "Uploaded $n backup file(s)"
