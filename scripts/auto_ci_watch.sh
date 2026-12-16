#!/usr/bin/env bash
# Akashic Wrist 全自动构建、测试、网关热更与无头模拟器视觉验收流水线
# 严守红线：
# - 仅可重启用户态 akashic-wrist-bridge.service，绝不触碰 akashic-core 容器 (SEC-003)
# - 强校验 aiot-toolkit@1.1.4、component:false、debug:false 与 .rpk <= 2.6 MiB (TST-003)
# - 输出结构化 JSON 报告与截图路径，便于 Agent 远程自动审图闭环
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
APP_DIR="$REPO_DIR/watch-app"
ASTRO_DIR="$REPO_DIR/spikes/local/astrobox"

RUN_GATEWAY=1
RUN_WATCH=1
RUN_EMU=1
RESTART_BRIDGE=0
SKIP_BAKE=0
SHOT_DIR="/tmp/wrist_auto_ci_shots"
JSON_REPORT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --gateway-only)
      RUN_WATCH=0
      RUN_EMU=0
      shift
      ;;
    --watch-only)
      RUN_GATEWAY=0
      shift
      ;;
    --skip-emu)
      RUN_EMU=0
      shift
      ;;
    --skip-bake)
      SKIP_BAKE=1
      shift
      ;;
    --restart-bridge)
      RESTART_BRIDGE=1
      shift
      ;;
    --shot-dir)
      SHOT_DIR="$2"
      shift 2
      ;;
    --json-report)
      JSON_REPORT="$2"
      shift 2
      ;;
    -h|--help)
      cat <<'USAGE'
Usage: scripts/auto_ci_watch.sh [options]
  --gateway-only     Run Python compile, gateway async tests, and 92-case suite only
  --watch-only       Build release .rpk and run headless Vela emulator replay only
  --skip-emu         Skip headless Vela_Miwear5 emulator replay
  --skip-bake        Skip bake_assets.py (reuse existing baked PNG assets)
  --restart-bridge   Restart systemd user service akashic-wrist-bridge.service and probe /healthz
  --shot-dir DIR     Directory for Vela emulator PNG screenshots (default: /tmp/wrist_auto_ci_shots)
  --json-report FILE Write structured machine-readable verification summary JSON
USAGE
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

cd "$REPO_DIR"

GATEWAY_STATUS="skipped"
SUITE_STATUS="skipped"
BRIDGE_STATUS="skipped"
RPK_PATH=""
RPK_VERSION=""
RPK_BYTES=0
RPK_SHA256=""
EMU_STATUS="skipped"

if [[ "$RUN_GATEWAY" -eq 1 ]]; then
  echo "[CI 1/5] Compiling Python scripts & running gateway async/diag regression tests..."
  python3 -m py_compile "$REPO_DIR"/scripts/*.py
  python3 -m unittest -v "$REPO_DIR/tests/test_wrist_gateway_async.py"
  GATEWAY_STATUS="passed"

  if [[ -d "/home/namei/.akashic/workspace/plugin-src/wrist" || -n "${WRIST_PLUGIN_PARENT:-}" ]]; then
    echo "[CI 2/5] Running 92-case wrist v0.7.0 isolated regression suite..."
    python3 "$REPO_DIR/tests/wrist_v070/run_suite.py"
    SUITE_STATUS="passed"
  else
    echo "[CI 2/5] Skipping 92-case plugin-src suite (plugin-src not mounted on this host)."
    SUITE_STATUS="skipped_no_plugin_src"
  fi
fi

if [[ "$RESTART_BRIDGE" -eq 1 ]]; then
  echo "[CI 3/5] Restarting user-level akashic-wrist-bridge.service (SEC-003: akashic-core untouched)..."
  systemctl --user restart akashic-wrist-bridge.service
  sleep 1
  systemctl --user is-active --quiet akashic-wrist-bridge.service
  curl -fsS http://127.0.0.1:12237/healthz >/dev/null
  BRIDGE_STATUS="active_healthy"
  echo "[CI 3/5] Bridge healthy on 127.0.0.1:12237"
fi

if [[ "$RUN_WATCH" -eq 1 ]]; then
  echo "[CI 4/5] Building signed release .rpk with locked aiot-toolkit@1.1.4..."
  if [[ "$SKIP_BAKE" -eq 0 ]]; then
    python3 "$APP_DIR/scripts/bake_assets.py"
  fi

  VER="$("$APP_DIR/node_modules/.bin/aiot" --version | tr -d '[:space:]')"
  if [[ "$VER" != "1.1.4" ]]; then
    echo "ERROR: Expected aiot-toolkit 1.1.4, got $VER" >&2
    exit 1
  fi

  cd "$APP_DIR"
  rm -rf dist build
  npm run release

  PKG="$(node -p "require('./src/manifest.json').package")"
  RPK_VERSION="$(node -p "require('./src/manifest.json').versionName")"
  RPK_PATH="$APP_DIR/dist/${PKG}.release.${RPK_VERSION}.rpk"
  if [[ ! -f "$RPK_PATH" ]]; then
    echo "ERROR: Release RPK missing: $RPK_PATH" >&2
    exit 1
  fi

  node -e '
const m = require("./build/manifest.json");
if (!m.packageInfo || m.packageInfo.component !== false) throw new Error("component must be false");
if (!m.config || m.config.debug !== false) throw new Error("debug must be false");
console.log("[CI 4/5] Verified manifest: toolkit=" + m.packageInfo.toolkit + " version=" + m.versionName + " component=false debug=false");
'

  RPK_BYTES="$(wc -c < "$RPK_PATH" | tr -d '[:space:]')"
  MAX_BYTES=$((26 * 1024 * 1024 / 10))
  if [[ "$RPK_BYTES" -gt "$MAX_BYTES" ]]; then
    echo "ERROR: RPK size ${RPK_BYTES}B exceeds 2.6 MiB budget (${MAX_BYTES}B)" >&2
    exit 1
  fi
  RPK_SHA256="$(sha256sum "$RPK_PATH" 2>/dev/null | awk '{print $1}' || shasum -a 256 "$RPK_PATH" | awk '{print $1}')"

  mkdir -p "$ASTRO_DIR"
  cp -f "$RPK_PATH" "$ASTRO_DIR/"
  echo "[CI 4/5] Staged RPK: $RPK_PATH (${RPK_BYTES}B, sha256=${RPK_SHA256:0:12}...)"

  if [[ "$RUN_EMU" -eq 1 ]]; then
    echo "[CI 5/5] Running headless Vela_Miwear5 3-screen replay & screenshot capture..."
    rm -rf "$SHOT_DIR"
    mkdir -p "$SHOT_DIR"
    node "$REPO_DIR/tests/wrist_v070/emu_replay_v0160.js" "$SHOT_DIR"
    EMU_STATUS="passed"
  fi
fi

SUMMARY_JSON="$(python3 - <<PY
import json, pathlib
shot_dir = pathlib.Path(${SHOT_DIR@Q})
shots = sorted(str(p) for p in shot_dir.glob("*.png")) if shot_dir.exists() else []
out = {
    "ok": True,
    "repo_head": "$(git -C "$REPO_DIR" rev-parse --short HEAD)",
    "branch": "$(git -C "$REPO_DIR" rev-parse --abbrev-ref HEAD)",
    "gateway_tests": ${GATEWAY_STATUS@Q},
    "v070_suite": ${SUITE_STATUS@Q},
    "bridge_service": ${BRIDGE_STATUS@Q},
    "rpk": {
        "path": ${RPK_PATH@Q},
        "version": ${RPK_VERSION@Q},
        "bytes": int(${RPK_BYTES:-0}),
        "sha256": ${RPK_SHA256@Q},
        "staged_astrobox": str(pathlib.Path(${ASTRO_DIR@Q}) / pathlib.Path(${RPK_PATH@Q}).name) if ${RPK_PATH@Q} else "",
    },
    "emulator": {
        "status": ${EMU_STATUS@Q},
        "shot_dir": str(shot_dir),
        "screenshots": shots,
    },
}
print(json.dumps(out, ensure_ascii=False, indent=2))
PY
)"

echo "=== AUTO CI SUMMARY ==="
echo "$SUMMARY_JSON"

if [[ -n "$JSON_REPORT" ]]; then
  mkdir -p "$(dirname "$JSON_REPORT")"
  printf '%s\n' "$SUMMARY_JSON" > "$JSON_REPORT"
fi
