#!/bin/zsh
# Usage: ./peer.sh a   or   ./peer.sh b   (run each in its own terminal tab)
cd "$(dirname "$0")"
case "$1" in
  a) export TORSHARE_HOME=$HOME/.torshare-a; PORT=8700 ;;
  b) export TORSHARE_HOME=$HOME/.torshare-b; PORT=8710 ;;
  *) echo "usage: $0 a|b"; exit 1 ;;
esac
mkdir -p "$TORSHARE_HOME/shared"
[ -z "$(ls -A "$TORSHARE_HOME/shared")" ] && echo "hello from peer $1" > "$TORSHARE_HOME/shared/hello-$1.txt"
exec .venv/bin/python torshare.py --port $PORT
