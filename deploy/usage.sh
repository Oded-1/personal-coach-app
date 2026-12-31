#!/usr/bin/env bash
# How many AI tokens the app uses, and what that would cost at API prices.
#
#   bash deploy/usage.sh          this month, per kind and per version of the app
#   bash deploy/usage.sh parts    which parts of what the coach reads are the big ones
set -euo pipefail
ssh coach-vm "cd coach-app && ~/.local/bin/uv run --no-dev python -m app.usage ${1:-}"
