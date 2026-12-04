#!/bin/sh
# Health check for the judge demo peer, run on the Pi by a user timer (or by hand).
# Fetches the peer's own /list through its own Tor (a full trip through the Tor network to the onion service).
# Writes one line per check to logs/health.log. After 2 failures in a row it restarts the demo service once
# (the onion key is kept, so the address does not change). Nothing is deleted.
D=${TORSHARE_DEMO_DIR:-$HOME/torshare-judge-demo}
LOG=$D/logs/health.log
STATE=$D/logs/health.failures
ADDR=$(sed -n 's/^Your address: \([a-z2-7]\{56\}\.onion\)$/\1/p' "$D/logs/peer.log" | tail -1)
NOW=$(date '+%Y-%m-%dT%H:%M:%S%z')
if [ -z "$ADDR" ]; then
  echo "$NOW FAIL no address in peer.log yet" >> "$LOG"
  exit 1
fi
if curl -sS --max-time 120 --socks5-hostname 127.0.0.1:8791 "http://$ADDR/list" 2>/dev/null | grep -q '"sha256"'; then
  echo 0 > "$STATE"
  echo "$NOW OK" >> "$LOG"
  exit 0
fi
N=$(( $(cat "$STATE" 2>/dev/null || echo 0) + 1 ))
echo "$N" > "$STATE"
echo "$NOW FAIL ($N in a row)" >> "$LOG"
if [ "$N" -ge 2 ]; then
  echo "$NOW restarting torshare-judge-demo" >> "$LOG"
  systemctl --user restart torshare-judge-demo.service
  echo 0 > "$STATE"
fi
exit 1
