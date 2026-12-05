#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VAR="$ROOT/var"
stop_pid() {
  local f="$1"
  if [[ -f "$f" ]]; then
    local p
    p=$(cat "$f" || true)
    if [[ -n "${p:-}" ]] && kill -0 "$p" 2>/dev/null; then
      kill "$p" 2>/dev/null || true
      sleep 1
      kill -0 "$p" 2>/dev/null && kill -9 "$p" 2>/dev/null || true
    fi
    rm -f "$f"
  fi
}
# d'abord le watchdog pour qu'il ne relance pas
stop_pid "$VAR/watchdog.pid"
stop_pid "$VAR/stress.pid"
echo "arrêté"
