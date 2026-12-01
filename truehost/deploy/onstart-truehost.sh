#!/bin/sh
# TrueHost autostart — installed as /root/onstart.sh on the deploy box.
# The Vast entrypoint (/.launch) runs this on EVERY instance start
# (output in /var/log/onstart.log). One boot path only: no cron involved
# (the image never starts the cron daemon).
# Launches the TrueHost supervisor detached, if not already running.
if pgrep -f "run-truehost.sh" >/dev/null 2>&1; then
  echo "truehost supervisor already running"
else
  nohup /root/truehost/deploy/run-truehost.sh >> /root/truehost/data/service.log 2>&1 &
  echo "truehost supervisor launched"
fi
