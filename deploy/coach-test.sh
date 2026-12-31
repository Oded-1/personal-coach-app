#!/usr/bin/env bash
# Run the coach's test set (bench/coach_eval.py) on the server, with the prompts and code you
# have on the Mac right now, committed or not. The live app isn't touched: this uses its own
# folder (~/coach-bench) and throwaway databases with a made-up athlete.
#
#   bash deploy/coach-test.sh run before
#   bash deploy/coach-test.sh compare before after
set -euo pipefail
cd "$(dirname "$0")/.."

COPYFILE_DISABLE=1 tar -cz --exclude '__pycache__' app bench prompts |
  ssh coach-vm 'mkdir -p coach-bench && cd coach-bench && rm -rf app bench prompts && tar -xz 2>/dev/null && ln -sf ~/coach-app/.env .env'
# printf %q keeps a case name with spaces ("stalled lift") in one piece on the other side.
ssh coach-vm "cd coach-bench && nice ~/coach-app/.venv/bin/python -m bench.coach_eval $(printf '%q ' "$@")"
