#!/bin/sh
# Creates two TorShare peer folders filled with synthetic files (random bytes and generated text only).
# Usage: sh demo/make_demo_files.sh [DIR]   (default: ./demo-peers)
set -e
D=${1:-./demo-peers}
if [ -e "$D" ] || [ -L "$D" ]; then
  printf 'Refusing to overwrite existing demo destination: %s\n' "$D" >&2
  exit 1
fi
mkdir "$D"
mkdir -p "$D/alice/shared" "$D/bob/shared"
head -c 3145728 /dev/urandom > "$D/alice/shared/field-recording.bin"
head -c 524288 /dev/urandom > "$D/bob/shared/sensor-log.bin"
printf 'Meeting notes (synthetic demo file)\n- agenda item one\n- agenda item two\n' > "$D/bob/shared/meeting-notes.txt"
printf 'hidden synthetic file: TorShare must not list or serve this\n' > "$D/bob/shared/.private-notes"
for f in "$D"/alice/shared/* "$D"/bob/shared/*; do
  if command -v sha256sum >/dev/null; then sha256sum "$f"; else shasum -a 256 "$f"; fi
done
echo "Created synthetic peers in $D (alice and bob)."
