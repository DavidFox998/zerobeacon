#!/bin/sh
# TrueHost box install — runs ON the deploy box as root, from /root/truehost.
# Retires the live-relay autostart, installs TrueHost, starts the service.
# Expects the TrueHost tree already extracted at /root/truehost
# (truehost.py, config.json, truehost/, data/, deploy/).
set -e
cd /root/truehost

echo "== 1. Retire the live relay =="
# The relay's autostart lived in /root/onstart.sh. Back it up, then replace
# it with the TrueHost autostart. The relay code itself is moved aside,
# inert, with its data intact — nothing is deleted.
if [ -f /root/onstart.sh ]; then
  cp /root/onstart.sh /root/onstart.sh.relay-RETIRED
  echo "backed up /root/onstart.sh -> /root/onstart.sh.relay-RETIRED"
fi
if [ -d /root/live-relay ]; then
  mv /root/live-relay /root/live-relay-RETIRED
  echo "moved /root/live-relay -> /root/live-relay-RETIRED (code + data intact, inert)"
fi
# Belt and braces: if the relay still runs somewhere else on this box, stop it.
pkill -f "live-relay" 2>/dev/null || true
pkill -f "relay/server.py" 2>/dev/null || true
pkill -f "relay/run.sh" 2>/dev/null || true

echo "== 2. Install TrueHost autostart =="
cp /root/truehost/deploy/onstart-truehost.sh /root/onstart.sh
chmod +x /root/onstart.sh
chmod +x /root/truehost/deploy/run-truehost.sh
chmod +x /root/truehost/truehost.py
mkdir -p /root/truehost/data/board
chmod 600 /root/truehost/data/.token 2>/dev/null || echo "WARNING: no data/.token — service will refuse to start"

echo "== 3. Start the service =="
# Kill any TrueHost supervisor already running (re-install path), then start.
pkill -f "run-truehost.sh" 2>/dev/null || true
sleep 1
nohup /root/truehost/deploy/run-truehost.sh >> /root/truehost/data/service.log 2>&1 &
sleep 3
echo "== 4. Verify =="
python3 -c "import urllib.request, json; print(json.load(urllib.request.urlopen('http://127.0.0.1:8080/api/status', timeout=10)))"
echo "== install complete: board should answer on :8080 (external 41307) =="
