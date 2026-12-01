#!/bin/sh
# TrueHost supervisor loop (runs on the deploy box, started by onstart.sh).
# Restarts the board service on crash; honors data/STOPPED (touch the file
# to stop the service — it will not restart until the flag is removed).
# One supervisor only: flock on data/supervisor.lock.
set -e
# This script lives in deploy/; the tree root (truehost.py, data/) is its parent.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DIR="$(dirname "$SCRIPT_DIR")"
cd "$DIR"
exec 9>"$DIR/data/supervisor.lock"
if ! flock -n 9; then
  echo "truehost supervisor already running — exiting" >&2
  exit 0
fi
while true; do
  if [ -f "$DIR/data/STOPPED" ]; then
    echo "STOPPED flag present — not starting" >&2
    sleep 10
    continue
  fi
  echo "starting truehost board service" >&2
  python3 "$DIR/truehost.py" serve --port 8080 >> "$DIR/data/service.log" 2>&1 || true
  echo "board service exited — restarting in 2s" >&2
  sleep 2
done
