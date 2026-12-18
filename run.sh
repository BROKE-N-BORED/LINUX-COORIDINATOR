#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PC_COORD_PYTHON:-python3}"
if ! "$PYTHON" -c "import PySide6" 2>/dev/null; then
  if [ -x "$HOME/pc-coordinator-venv/bin/python" ]; then PYTHON="$HOME/pc-coordinator-venv/bin/python"; fi
fi
# Headless mode needs no GUI libraries
if [[ "${1:-}" == "--headless" ]]; then
  PYTHONPATH="$DIR" exec "$PYTHON" -m pc_coordinator "$@"
fi
PYTHONPATH="$DIR" exec "$PYTHON" -m pc_coordinator "$@"
