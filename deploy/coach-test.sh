#!/usr/bin/env bash
# Run the coach's test sets on the server, with the prompts and code you have on the Mac right
# now, committed or not. The live app isn't touched: this uses its own folder (~/coach-bench)
# and throwaway databases with a made-up athlete.
#
#   bash deploy/coach-test.sh run before                  our own 12 situations (bench/coach_eval.py)
#   bash deploy/coach-test.sh compare before after
#   bash deploy/coach-test.sh blind check                 the other AI's situations (bench/blind.py)
#   bash deploy/coach-test.sh blind run first
#   bash deploy/coach-test.sh usage                       tokens used by all test runs
set -euo pipefail
cd "$(dirname "$0")/.."

MODULE=bench.coach_eval
if [ "${1:-}" = blind ]; then MODULE=bench.blind; shift; fi
if [ "${1:-}" = usage ]; then MODULE=app.usage; shift; fi

# Which version is being tested: the commit, with a + if there are changes on top of it.
VERSION=$(git log -1 --format=%h)
[ -z "$(git status --porcelain app prompts)" ] || VERSION="$VERSION+"

FILES=(app bench prompts)
CASES=data/bench/blind-cases.json
if [ -f "$CASES" ]; then FILES+=("$CASES"); fi
COPYFILE_DISABLE=1 tar -cz --exclude '__pycache__' "${FILES[@]}" |
  ssh coach-vm 'mkdir -p coach-bench && cd coach-bench && rm -rf app bench prompts && tar -xz 2>/dev/null && ln -sf ~/coach-app/.env .env'
# printf %q keeps a case name with spaces ("stalled lift") in one piece on the other side.
ARGS=""
if [ $# -gt 0 ]; then ARGS=$(printf '%q ' "$@"); fi
ssh coach-vm "cd coach-bench && COACH_VERSION=$VERSION nice ~/coach-app/.venv/bin/python -m $MODULE $ARGS"
