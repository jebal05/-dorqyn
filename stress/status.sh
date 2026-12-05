#!/bin/bash
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VAR="$ROOT/var"
echo "=== statut test de charge Dorqyn ==="
echo "heure Paris: $(TZ=Europe/Paris date '+%Y-%m-%d %H:%M:%S %Z')"
for f in watchdog.pid stress.pid; do
  if [[ -f "$VAR/$f" ]] && kill -0 "$(cat "$VAR/$f")" 2>/dev/null; then
    echo "$f: $(cat "$VAR/$f") (vivant)"
  else
    echo "$f: arrêté"
  fi
done
if [[ -f "$VAR/stress.heartbeat" ]]; then
  echo "heartbeat:"
  cat "$VAR/stress.heartbeat"
  echo
fi
if [[ -f "$VAR/stress_journal.sqlite" ]]; then
  "$ROOT/.venv/bin/python3" - << PY
import sqlite3
c=sqlite3.connect("$VAR/stress_journal.sqlite")
print("plans:", c.execute("select count(*) from analyses").fetchone()[0],
      "uniques:", c.execute("select count(*) from analyses where is_duplicate=0").fetchone()[0],
      "doublons:", c.execute("select count(*) from analyses where is_duplicate=1").fetchone()[0])
print("par symbole/unité:")
for r in c.execute("select symbol,timeframe,count(*),sum(is_duplicate) from analyses group by 1,2 order by 1,2"):
    print(" ", r)
PY
fi
echo "--- dernières lignes du journal ---"
tail -n 15 "$VAR/stress.log" 2>/dev/null || true
