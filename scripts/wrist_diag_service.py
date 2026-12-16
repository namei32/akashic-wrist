#!/usr/bin/env python3
"""Akashic Wrist 热参数下发（tuning）与真机轻遥测（POST/GET /debug/telemetry）服务。

边界约束（严守 SEC-001 / LNK-001）：
- 热参数文件 `plugin-data/wrist-local/wrist_tuning.json` 权限 `0600`，桥接层严格只读，全部参数做硬边界钳制；
- 缺省无非默认项且诊断窗未激活时返回 `{}`，对 `GET /world` 零字节增量；
- 遥测仅写入隔离环形文件 `plugin-data/wrist-local/wrist_telemetry.jsonl`（`0600`，超 `512 KiB` 自动滚动保留最新 200 条），绝不写入 `watch/` 认知档案；
- 仅接受白名单标量遥测字段，绝不接受任意命令或 prompt。
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any

from wrist_brief_service import _atomic_write_json, now_cst

DEFAULT_DATA_DIR = Path("/home/namei/.akashic/workspace/plugin-data/wrist-local")
TELEMETRY_MAX_BYTES = 512 * 1024
TELEMETRY_KEEP_LINES = 200
VALID_TELEMETRY_KINDS = frozenset({"boot", "session", "sensor", "error", "perf"})

DEFAULT_TUNING: dict[str, Any] = {
    "poll_ms": 15000,
    "awake_music_ms": 300000,
    "lyric_offset_ms": 0,
    "accel_enabled": False,
    "accel_alpha": 0.06,
    "accel_ratio": 0.45,
    "accel_min": 0.65,
    "accel_peaks": 2,
    "accel_window_ms": 1200,
    "accel_debounce_ms": 180,
    "accel_auto_stop_ms": 20000,
    "idle_anim": False,
    "diag_until_ts": 0,
    "diag_sensor": False,
}

_INT_BOUNDS: dict[str, tuple[int, int]] = {
    "poll_ms": (4000, 30000),
    "awake_music_ms": (60000, 600000),
    "lyric_offset_ms": (-15000, 15000),
    "accel_peaks": (1, 4),
    "accel_window_ms": (400, 3000),
    "accel_debounce_ms": (80, 600),
    "accel_auto_stop_ms": (10000, 90000),
}

_FLOAT_BOUNDS: dict[str, tuple[float, float]] = {
    "accel_alpha": (0.05, 0.45),
    "accel_ratio": (0.25, 2.0),
    "accel_min": (0.2, 8.0),
}

_TELEMETRY_IO_LOCK = threading.Lock()


def sanitize_tuning_dict(raw: Mapping[str, Any], *, now_ts: int | None = None) -> dict[str, Any]:
    """将原始调参字典钳制到安全范围，仅保留非默认值与未过期诊断窗。"""
    cur_ts = int(time.time()) if now_ts is None else int(now_ts)
    out: dict[str, Any] = {}

    for key, (lo, hi) in _INT_BOUNDS.items():
        if key not in raw:
            continue
        val = raw.get(key)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        clamped = max(lo, min(hi, int(round(val))))
        if clamped != DEFAULT_TUNING[key]:
            out[key] = clamped

    for key, (lo, hi) in _FLOAT_BOUNDS.items():
        if key not in raw:
            continue
        val = raw.get(key)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        clamped = round(max(lo, min(hi, float(val))), 3)
        if abs(clamped - float(DEFAULT_TUNING[key])) >= 1e-6:
            out[key] = clamped

    if raw.get("idle_anim") is True:
        out["idle_anim"] = True
    if raw.get("accel_enabled") is True:
        out["accel_enabled"] = True

    diag_until = raw.get("diag_until_ts")
    if not isinstance(diag_until, bool) and isinstance(diag_until, (int, float)):
        until_int = int(diag_until)
        if until_int > cur_ts:
            out["diag_until_ts"] = until_int
            if raw.get("diag_sensor") is True:
                out["diag_sensor"] = True

    return out


def load_tuning_overrides(tuning_path: Path, *, now_ts: int | None = None) -> dict[str, Any]:
    """严格只读加载热参数覆写；文件缺失或损坏时平滑回退空字典。"""
    if not tuning_path.exists():
        return {}
    try:
        raw = json.loads(tuning_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        return sanitize_tuning_dict(raw, now_ts=now_ts)
    except Exception:
        return {}


def _sanitize_telemetry_data(raw_data: object) -> dict[str, Any]:
    if not isinstance(raw_data, Mapping):
        return {}
    clean: dict[str, Any] = {}
    for raw_k, raw_v in raw_data.items():
        if len(clean) >= 16:
            break
        key = str(raw_k or "").strip()[:32]
        if not key:
            continue
        if isinstance(raw_v, bool) or raw_v is None:
            clean[key] = raw_v
        elif isinstance(raw_v, int):
            clean[key] = raw_v
        elif isinstance(raw_v, float):
            clean[key] = round(raw_v, 4)
        elif isinstance(raw_v, str):
            clean[key] = " ".join(raw_v.strip().split())[:160]
    return clean


def _rotate_telemetry_if_needed(telemetry_path: Path) -> None:
    try:
        if telemetry_path.stat().st_size <= TELEMETRY_MAX_BYTES:
            return
        lines = telemetry_path.read_text(encoding="utf-8", errors="replace").splitlines()
        kept = [ln for ln in lines[-TELEMETRY_KEEP_LINES:] if ln.strip()]
        fd, tmp_name = tempfile.mkstemp(prefix=".wrist_tel.", suffix=".tmp", dir=str(telemetry_path.parent))
        try:
            os.chmod(tmp_name, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write("\n".join(kept) + ("\n" if kept else ""))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, telemetry_path)
            os.chmod(telemetry_path, 0o600)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
    except OSError:
        pass


def record_telemetry(
    telemetry_path: Path,
    payload: Mapping[str, Any],
    *,
    client_version: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """将白名单化的端侧遥测摘要原子追加写入隔离环形文件。"""
    cur = now or now_cst()
    kind = str(payload.get("kind") or "").strip().lower()
    if kind not in VALID_TELEMETRY_KINDS:
        return {"ok": False, "error": "invalid_telemetry_kind"}

    ver = str(client_version or payload.get("version") or "").strip()[:24]
    mode = str(payload.get("mode") or "").strip()[:24]
    page_idx = payload.get("page_idx")
    batt = payload.get("battery_pct")

    record: dict[str, Any] = {
        "ts": int(cur.timestamp()),
        "at": cur.isoformat(timespec="seconds"),
        "version": ver or "unknown",
        "kind": kind,
        "page_idx": int(page_idx) if isinstance(page_idx, int) and not isinstance(page_idx, bool) else -1,
        "mode": mode,
        "battery_pct": int(batt) if isinstance(batt, (int, float)) and not isinstance(batt, bool) else -1,
        "data": _sanitize_telemetry_data(payload.get("data")),
    }
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    if len(line.encode("utf-8")) > 2048:
        return {"ok": False, "error": "telemetry_payload_too_large"}

    with _TELEMETRY_IO_LOCK:
        telemetry_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        fd = os.open(str(telemetry_path), flags, 0o600)
        try:
            os.chmod(telemetry_path, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                fh.flush()
                os.fsync(fh.fileno())
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        _rotate_telemetry_if_needed(telemetry_path)

    return {"ok": True, "kind": kind, "ts": record["ts"]}


def read_recent_telemetry(
    telemetry_path: Path,
    *,
    limit: int = 30,
    kind: str = "",
) -> dict[str, Any]:
    """只读返回最近 N 条遥测记录，供远程排障与 SG-4/5/6 数据采集。"""
    cap = max(1, min(100, int(limit)))
    want_kind = str(kind or "").strip().lower()
    items: list[dict[str, Any]] = []
    if telemetry_path.exists():
        try:
            raw_lines = telemetry_path.read_text(encoding="utf-8", errors="replace").splitlines()
            for raw in reversed(raw_lines):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                if want_kind and str(obj.get("kind") or "").lower() != want_kind:
                    continue
                items.append(obj)
                if len(items) >= cap:
                    break
        except OSError:
            pass
    items.reverse()
    return {"ok": True, "count": len(items), "items": items}


def _cli() -> int:
    ap = argparse.ArgumentParser(description="Manage wrist_tuning.json and inspect wrist_telemetry.jsonl")
    ap.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_show = sub.add_parser("show", help="Show active tuning overrides")
    p_show.add_argument("--all", action="store_true", help="Show merged defaults + overrides")

    p_diag = sub.add_parser("diag-on", help="Enable temporary diagnostic telemetry window")
    p_diag.add_argument("--minutes", type=int, default=15, help="Duration in minutes (1..120)")
    p_diag.add_argument("--sensor", action="store_true", help="Also run one-shot 15s SG-4 accelerometer probe onShow")

    sub.add_parser("diag-off", help="Disable diagnostic telemetry window immediately")

    p_set = sub.add_parser("set", help="Update one or more tuning parameters")
    p_set.add_argument("--poll-ms", type=int)
    p_set.add_argument("--awake-music-ms", type=int)
    p_set.add_argument("--lyric-offset-ms", type=int)
    p_set.add_argument("--accel-alpha", type=float)
    p_set.add_argument("--accel-ratio", type=float)
    p_set.add_argument("--accel-min", type=float)
    p_set.add_argument("--accel-peaks", type=int)
    p_set.add_argument("--accel-window-ms", type=int)
    p_set.add_argument("--accel-debounce-ms", type=int)
    p_set.add_argument("--accel-auto-stop-ms", type=int)
    p_set.add_argument("--idle-anim", dest="idle_anim", action="store_true", default=None)
    p_set.add_argument("--no-idle-anim", dest="idle_anim", action="store_false")
    p_set.add_argument("--accel-enabled", dest="accel_enabled", action="store_true", default=None)
    p_set.add_argument("--no-accel-enabled", dest="accel_enabled", action="store_false")
    p_set.add_argument("--reset", action="store_true", help="Clear all overrides back to clean defaults")

    p_tail = sub.add_parser("tail", help="Read recent telemetry entries")
    p_tail.add_argument("--limit", type=int, default=20)
    p_tail.add_argument("--kind", default="")

    args = ap.parse_args()
    data_dir = Path(args.data_dir)
    tuning_path = data_dir / "wrist_tuning.json"
    telemetry_path = data_dir / "wrist_telemetry.jsonl"
    now_ts = int(time.time())

    if args.cmd == "show":
        active = load_tuning_overrides(tuning_path, now_ts=now_ts)
        if args.all:
            merged = dict(DEFAULT_TUNING)
            merged.update(active)
            print(json.dumps({"defaults_merged": merged, "active_overrides": active}, ensure_ascii=False, indent=2))
        else:
            print(json.dumps(active, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "diag-on":
        mins = max(1, min(120, int(args.minutes)))
        cur = load_tuning_overrides(tuning_path, now_ts=now_ts)
        cur["diag_until_ts"] = now_ts + mins * 60
        if args.sensor:
            cur["diag_sensor"] = True
        else:
            cur.pop("diag_sensor", None)
        cleaned = sanitize_tuning_dict(cur, now_ts=now_ts)
        _atomic_write_json(tuning_path, cleaned)
        print(json.dumps({"ok": True, "tuning_path": str(tuning_path), "active": cleaned}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "diag-off":
        cur = load_tuning_overrides(tuning_path, now_ts=now_ts)
        cur.pop("diag_until_ts", None)
        cur.pop("diag_sensor", None)
        cleaned = sanitize_tuning_dict(cur, now_ts=now_ts)
        _atomic_write_json(tuning_path, cleaned)
        print(json.dumps({"ok": True, "tuning_path": str(tuning_path), "active": cleaned}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "set":
        if args.reset:
            _atomic_write_json(tuning_path, {})
            print(json.dumps({"ok": True, "tuning_path": str(tuning_path), "active": {}}, ensure_ascii=False, indent=2))
            return 0
        cur = load_tuning_overrides(tuning_path, now_ts=now_ts)
        mapping = {
            "poll_ms": args.poll_ms,
            "awake_music_ms": args.awake_music_ms,
            "lyric_offset_ms": args.lyric_offset_ms,
            "accel_enabled": args.accel_enabled,
            "accel_alpha": args.accel_alpha,
            "accel_ratio": args.accel_ratio,
            "accel_min": args.accel_min,
            "accel_peaks": args.accel_peaks,
            "accel_window_ms": args.accel_window_ms,
            "accel_debounce_ms": args.accel_debounce_ms,
            "accel_auto_stop_ms": args.accel_auto_stop_ms,
            "idle_anim": args.idle_anim,
        }
        for k, v in mapping.items():
            if v is not None:
                cur[k] = v
        cleaned = sanitize_tuning_dict(cur, now_ts=now_ts)
        _atomic_write_json(tuning_path, cleaned)
        print(json.dumps({"ok": True, "tuning_path": str(tuning_path), "active": cleaned}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "tail":
        out = read_recent_telemetry(telemetry_path, limit=args.limit, kind=args.kind)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(_cli())
