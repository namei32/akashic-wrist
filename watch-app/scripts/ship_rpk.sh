#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REPO_DIR="$(cd "$APP_DIR/.." && pwd)"
SHOT_DIR="${1:-/home/namei/.akashic/workspace/.shots}"
ASTRO_DIR="$REPO_DIR/spikes/local/astrobox"
WS_OUT="/home/namei/.akashic/workspace/prototypes/wrist-design"

echo "[1/5] Baking 432x514 Decision Pad assets..."
python3 "$APP_DIR/scripts/bake_assets.py"

echo "[2/5] Checking locked aiot-toolkit@1.1.4..."
VER="$("$APP_DIR/node_modules/.bin/aiot" --version | tr -d '[:space:]')"
if [ "$VER" != "1.1.4" ]; then
  echo "ERROR: Expected aiot-toolkit 1.1.4, got $VER" >&2
  exit 1
fi

echo "[3/5] Building signed release .rpk..."
cd "$APP_DIR"
rm -rf dist build
npm run release

PKG="$(node -p "require('./src/manifest.json').package")"
VNAME="$(node -p "require('./src/manifest.json').versionName")"
RPK="$APP_DIR/dist/${PKG}.release.${VNAME}.rpk"

if [ ! -f "$RPK" ]; then
  echo "ERROR: Release RPK not generated: $RPK" >&2
  exit 1
fi

# Verify component:false & debug:false in compiled manifest
node -e '
const m = require("./build/manifest.json");
if (!m.packageInfo || m.packageInfo.component !== false) throw new Error("component must be false");
if (!m.config || m.config.debug !== false) throw new Error("debug must be false");
console.log("[3/5] Verified build/manifest.json: toolkit=" + m.packageInfo.toolkit + " component=false debug=false");
'

echo "[4/5] Running headless Vela 5.0 emulator install & screenshot..."
node "$APP_DIR/scripts/emu_test_and_shot.js" "$RPK" "$SHOT_DIR" --prefix=pad_idle

echo "[5/5] Syncing .rpk to AstroBox & workspace drop folders..."
mkdir -p "$ASTRO_DIR" "$WS_OUT"
cp -f "$RPK" "$ASTRO_DIR/"
cp -f "$RPK" "$WS_OUT/"

echo "DONE:"
echo "  RPK:  $RPK ($(du -h "$RPK" | cut -f1))"
echo "  MAIN: $SHOT_DIR/pad_idle_main.png"
echo "  POKE: $SHOT_DIR/pad_idle_poke.png"
