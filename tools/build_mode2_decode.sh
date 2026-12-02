#!/usr/bin/env bash
set -euo pipefail

# Build IRremoteESP8266 mode2_decode for this host and install into critter-bridge/tools/.
# Usage: ./tools/build_mode2_decode.sh [IRREMOTE_VERSION]
# Default version matches Firefly's platformio.ini pin.

VERSION="${1:-v2.8.6}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$SCRIPT_DIR/mode2_decode"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "==> Building IRremoteESP8266 mode2_decode ($VERSION) for $(uname -m)"
git clone --depth 1 --branch "$VERSION" https://github.com/crankyoldgit/IRremoteESP8266.git "$TMP/IRremoteESP8266"
make -C "$TMP/IRremoteESP8266/tools" -j"$(nproc 2>/dev/null || echo 2)" mode2_decode
cp "$TMP/IRremoteESP8266/tools/mode2_decode" "$OUT"
chmod +x "$OUT"
echo "==> Installed: $OUT"
file "$OUT" || true
