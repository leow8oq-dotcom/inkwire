#!/usr/bin/env bash
# Daily InkWire run for cron / WSL. Drafts only; never posts to X.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [[ -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi
python -m inkwire run --dry-run
