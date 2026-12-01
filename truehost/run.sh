#!/bin/sh
# TrueHost v0 — local run: render the board and serve it on :8080.
# On the deploy box, deploy/run-truehost.sh is the supervisor instead.
set -e
cd "$(dirname "$0")"
python3 truehost.py seed
python3 truehost.py board
python3 truehost.py ledger --verify
echo "board at data/board/index.html — serving on :8080 (Ctrl-C to stop)"
exec python3 truehost.py serve --port 8080
