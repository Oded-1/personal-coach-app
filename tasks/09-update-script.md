# Task 09: `deploy/update.sh` (you write this)

## Goal
One command on your **Mac** that ships your latest code to the server safely:

```bash
bash deploy/update.sh
```

## What it should do, in order
1. **Refuse to ship broken code.** Run the tests locally; stop if any fail.
2. **Refuse to ship uncommitted work.** The server gets code through git, so only committed code goes. If `git status` shows changes, stop and say so.
3. **Back up the server first**, so a bad update can always be undone: on the server, run the backup with `--reason before-update`.
4. **Send the code:** `git push vm main`.
5. **Update packages and restart:** on the server, `uv sync --no-dev`, then restart the `coach` service.
6. **Check it's alive:** ask the server's `/api/health` (from the server itself is easiest) and print OK or the last log lines.
7. **Bonus: keep a copy on your Mac.** Download the newest `.db.gz` from the server into a folder on your Mac (e.g. `~/CoachBackups/`). Now you have a copy outside Google too.

## Hints (not the solution)
- Start the file with `#!/usr/bin/env bash` and `set -euo pipefail`. Look up what each of the three flags does, and why they matter in a script that touches your server.
- Run a command on the server: `ssh coach-vm 'cd coach-app && some command'`. Everything inside the quotes runs **there**.
- On the server, `uv` is in `~/.local/bin` and needs `UV_PYTHON_DOWNLOADS=never` (why? see `deploy/coach.service`). Over ssh your PATH may not include it, so call it by its full path or `export` first.
- Restarting a service needs `sudo systemctl restart coach`.
- Is the tree clean? `git status --porcelain` prints nothing when it is. In bash: `if [ -n "$(…)" ]; then …; fi`.
- Wait a moment after restarting before the health check. The app needs a second or two to start. A small loop with `curl -fsS` and `sleep 1` beats one fixed long sleep.
- Copying a file from the server: `scp coach-vm:coach-app/data/backups/<name> ~/CoachBackups/`. To find the newest name: `ssh coach-vm 'ls -t coach-app/data/backups/*.db.gz | head -1'`.
- Put the server's name in one variable at the top (`SERVER=coach-vm`), so it's easy to change.

## Test it
- Change some text on a page, commit, run the script, reload the app on your phone. You should see the change.
- Make a test fail on purpose, then run the script: it must stop **before** touching the server.
- Leave a file uncommitted: it must stop too.

## When you're done
Ask Claude to review it. You'll get comments, not a rewrite.
