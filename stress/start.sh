#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VAR="$ROOT/var"
PYTHON="$ROOT/.venv/bin/python3"
mkdir -p "$VAR"
# Déjà en cours ?
if [[ -f "$VAR/watchdog.pid" ]] && kill -0 "$(cat "$VAR/watchdog.pid")" 2>/dev/null; then
  echo "déjà lancé, watchdog pid=$(cat "$VAR/watchdog.pid") runner pid=$(cat "$VAR/stress.pid" 2>/dev/null || echo '?')"
  exit 0
fi
cd "$ROOT"
nohup "$PYTHON" -u "$ROOT/stress/watchdog.py" >> "$VAR/watchdog.log" 2>&1 &
echo $! > "$VAR/watchdog.pid"
sleep 1
echo "watchdog pid=$(cat "$VAR/watchdog.pid") runner pid=$(cat "$VAR/stress.pid" 2>/dev/null || echo '...')"
