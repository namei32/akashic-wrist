#!/usr/bin/env python3
"""REDMI Watch 6 安全自动化侧载编排器与 SG-7 探针。

安全铁律（严守 docs/design/05-hardware-toolchain-and-verification.md & TST-003）：
1. 制品门禁：校验 .rpk 存在、体积 <= 2.6 MiB、zip 内 manifest.json 满足 debug=false 与 component=false；
2. 蓝牙防掉 Bond 冷却锁：默认 4 小时内禁止重复抢占蓝牙通道（sideload_state.json，权限 0600），
   防止短时高频切换导致 Link Key 失效（bondState=10）；
3. 默认仅使用 `am force-stop com.mi.health` 避免 `pm disable-user`，仅当显式传入 `--allow-disable-mi-health` 时才执行；
4. `try / finally` 强制恢复：无论成功、超时或中断，必定强退 AstroBox 并恢复小米运动健康在线；
5. 支持 `--probe-sg7` 只读硬件/Intent 探针，在实操前核验手机 ADB 连通性、AstroBox ACTION_VIEW .rpk 路由与蓝牙 Bond 状态。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from wrist_brief_service import _atomic_write_json  # noqa: E402

DEFAULT_STATE_PATH = Path("/home/namei/.akashic/workspace/plugin-data/wrist-local/sideload_state.json")
MAX_RPK_BYTES = int(2.6 * 1024 * 1024)
DEFAULT_COOLDOWN_HOURS = 4.0
MI_HEALTH_PKG = "com.mi.health"
ASTROBOX_PKG = "moe.astralsight.astrobox"
ASTROBOX_ACTIVITY = "moe.astralsight.astrobox/.MainActivity"
PHONE_STAGE_DIR = "/sdcard/Download/akashic-wrist"


class SideloadGateError(RuntimeError):
    """Raised when a pre-flight safety or artifact gate blocks sideloading."""


def verify_rpk_artifact(rpk_path: Path) -> dict[str, Any]:
    """校验待侧载 .rpk 符合 TST-003 工具链与包体红线。"""
    if not rpk_path.is_file():
        raise SideloadGateError(f"RPK file not found: {rpk_path}")
    size_bytes = rpk_path.stat().st_size
    if size_bytes <= 0 or size_bytes > MAX_RPK_BYTES:
        raise SideloadGateError(f"RPK size {size_bytes}B out of allowed range (1..{MAX_RPK_BYTES}B)")

    sha256 = hashlib.sha256(rpk_path.read_bytes()).hexdigest()
    manifest: dict[str, Any] = {}
    try:
        with zipfile.ZipFile(rpk_path, "r") as zf:
            if "manifest.json" not in zf.namelist():
                raise SideloadGateError("RPK archive missing manifest.json")
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    except zipfile.BadZipFile as exc:
        raise SideloadGateError(f"Invalid RPK zip archive: {exc}") from exc

    pkg_info = manifest.get("packageInfo") or {}
    cfg = manifest.get("config") or {}
    if pkg_info.get("component") is not False:
        raise SideloadGateError(f"Unsafe RPK: packageInfo.component={pkg_info.get('component')!r}, expected False")
    if cfg.get("debug") is not False:
        raise SideloadGateError(f"Unsafe RPK: config.debug={cfg.get('debug')!r}, expected False")

    return {
        "path": str(rpk_path.resolve()),
        "name": rpk_path.name,
        "package": str(manifest.get("package") or ""),
        "version": str(manifest.get("versionName") or ""),
        "version_code": manifest.get("versionCode"),
        "toolkit": str(pkg_info.get("toolkit") or ""),
        "bytes": size_bytes,
        "sha256": sha256,
    }


def load_sideload_state(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return {"last_sideload_ts": 0, "last_version": "", "last_sha256": "", "history": []}
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except Exception:
        pass
    return {"last_sideload_ts": 0, "last_version": "", "last_sha256": "", "history": []}


def check_bond_cooldown(
    state_path: Path,
    *,
    cooldown_hours: float = DEFAULT_COOLDOWN_HOURS,
    now_ts: int | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """校验蓝牙防掉 Bond 冷却窗（默认 4 小时），防止短时高频抢占经典蓝牙通道。"""
    cur = int(time.time()) if now_ts is None else int(now_ts)
    state = load_sideload_state(state_path)
    last_ts = int(state.get("last_sideload_ts") or 0)
    cooldown_s = int(max(0.0, cooldown_hours) * 3600)
    elapsed_s = max(0, cur - last_ts) if last_ts > 0 else cooldown_s + 1
    remaining_s = max(0, cooldown_s - elapsed_s) if last_ts > 0 else 0

    if remaining_s > 0 and not force:
        raise SideloadGateError(
            f"Bond protection cooldown active: {remaining_s}s remaining "
            f"(last sideload at ts={last_ts}, cooldown={cooldown_hours}h). "
            "Pass --force-bypass-cooldown only when intentionally overriding."
        )
    return {"allowed": True, "last_sideload_ts": last_ts, "remaining_s": remaining_s, "forced": force}


def record_sideload_attempt(
    state_path: Path,
    *,
    artifact: dict[str, Any],
    status: str,
    note: str = "",
    now_ts: int | None = None,
) -> None:
    cur = int(time.time()) if now_ts is None else int(now_ts)
    state = load_sideload_state(state_path)
    state["last_sideload_ts"] = cur
    state["last_version"] = artifact.get("version") or ""
    state["last_sha256"] = artifact.get("sha256") or ""
    state["last_status"] = status
    history = list(state.get("history") or [])
    history.append(
        {
            "ts": cur,
            "version": artifact.get("version") or "",
            "sha256": str(artifact.get("sha256") or "")[:12],
            "status": status,
            "note": note[:200],
        }
    )
    state["history"] = history[-20:]
    _atomic_write_json(state_path, state)


def _run_adb(adb_bin: str, serial: str, args: list[str], *, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    cmd = [adb_bin]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    return subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _parse_attached_devices(adb_devices_stdout: str) -> list[str]:
    """解析 `adb devices` 或 `adb devices -l`（兼容 Tab 与空格分隔）的在线设备行。"""
    attached: list[str] = []
    for raw in adb_devices_stdout.splitlines()[1:]:
        line = raw.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            attached.append(line)
    return attached


def probe_sg7(adb_bin: str, serial: str) -> dict[str, Any]:
    """只读 SG-7 探针：核验 ADB 连通性、AstroBox 包/Intent 解析能力与蓝牙 Bond 状态。"""
    devs = _run_adb(adb_bin, "", ["devices", "-l"])
    attached = _parse_attached_devices(devs.stdout)
    report: dict[str, Any] = {
        "adb_bin": adb_bin,
        "attached_devices": attached,
        "ready": False,
    }
    if not attached:
        report["error"] = "no_adb_device_attached"
        return report

    chosen = serial or attached[0].split()[0]
    report["serial"] = chosen

    astro_pkg = _run_adb(adb_bin, chosen, ["shell", "pm", "path", ASTROBOX_PKG])
    mi_pkg = _run_adb(adb_bin, chosen, ["shell", "pm", "path", MI_HEALTH_PKG])
    intent_res = _run_adb(
        adb_bin,
        chosen,
        [
            "shell",
            "cmd",
            "package",
            "resolve-activity",
            "--brief",
            "-a",
            "android.intent.action.VIEW",
            "-d",
            f"file://{PHONE_STAGE_DIR}/probe.rpk",
            "-n",
            ASTROBOX_ACTIVITY,
        ],
    )
    bt_dump = _run_adb(adb_bin, chosen, ["shell", "dumpsys", "bluetooth_manager"])
    bt_lines = [
        ln.strip()
        for ln in bt_dump.stdout.splitlines()
        if any(k in ln.lower() for k in ("redmi watch", "bonded", "bondstate", "state:"))
    ][:20]

    report["astrobox_installed"] = astro_pkg.returncode == 0 and "package:" in astro_pkg.stdout
    report["mi_health_installed"] = mi_pkg.returncode == 0 and "package:" in mi_pkg.stdout
    report["intent_resolve_rc"] = intent_res.returncode
    report["intent_resolve_out"] = (intent_res.stdout or intent_res.stderr).strip()[:300]
    report["bt_summary"] = bt_lines
    report["ready"] = bool(report["astrobox_installed"] and report["mi_health_installed"])
    return report


def run_sideload(
    *,
    rpk_path: Path,
    state_path: Path,
    adb_bin: str = "adb",
    serial: str = "",
    cooldown_hours: float = DEFAULT_COOLDOWN_HOURS,
    force_bypass_cooldown: bool = False,
    allow_disable_mi_health: bool = False,
    wait_install_sec: int = 25,
    dry_run: bool = False,
    adb_runner: Any = None,
) -> dict[str, Any]:
    """执行带硬安全锁与 finally 强制恢复的自动化侧载流程。"""
    runner = adb_runner or _run_adb
    artifact = verify_rpk_artifact(rpk_path)
    cooldown = check_bond_cooldown(
        state_path,
        cooldown_hours=cooldown_hours,
        force=force_bypass_cooldown,
    )

    remote_rpk = f"{PHONE_STAGE_DIR}/{artifact['name']}"
    steps_log: list[str] = []

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "artifact": artifact,
            "cooldown": cooldown,
            "planned_remote_rpk": remote_rpk,
            "allow_disable_mi_health": allow_disable_mi_health,
        }

    # Check device connectivity before mutating any app state
    devs = runner(adb_bin, "", ["devices", "-l"])
    attached = _parse_attached_devices(devs.stdout)
    if not attached:
        raise SideloadGateError("No ADB device connected; connect Xiaomi 14 via USB or wireless ADB first.")
    chosen = serial or attached[0].split()[0]

    mi_disabled = False
    status = "failed"
    note = ""
    try:
        # 1. Stage .rpk onto phone storage
        runner(adb_bin, chosen, ["shell", "mkdir", "-p", PHONE_STAGE_DIR])
        push_res = runner(adb_bin, chosen, ["push", str(rpk_path), remote_rpk], timeout=60)
        if push_res.returncode != 0:
            raise RuntimeError(f"adb push failed: {(push_res.stderr or push_res.stdout).strip()}")
        steps_log.append(f"pushed:{remote_rpk}")

        # 2. Release Bluetooth link cleanly (prefer force-stop; avoid pm disable unless explicitly opted in)
        runner(adb_bin, chosen, ["shell", "am", "force-stop", MI_HEALTH_PKG])
        steps_log.append("stopped:com.mi.health")
        if allow_disable_mi_health:
            runner(adb_bin, chosen, ["shell", "pm", "disable-user", "--user", "0", MI_HEALTH_PKG])
            mi_disabled = True
            steps_log.append("disabled:com.mi.health")

        # 3. Launch AstroBox directly with ACTION_VIEW .rpk Intent (verified via APK manifest)
        launch_res = runner(
            adb_bin,
            chosen,
            [
                "shell",
                "am",
                "start",
                "-a",
                "android.intent.action.VIEW",
                "-d",
                f"file://{remote_rpk}",
                "-n",
                ASTROBOX_ACTIVITY,
            ],
        )
        steps_log.append(f"launched_astrobox_intent:rc={launch_res.returncode}")
        if wait_install_sec > 0:
            time.sleep(wait_install_sec)

        status = "dispatched_await_verify"
        note = "RPK pushed & AstroBox launched; recovered com.mi.health in finally"
    except Exception as exc:
        status = "error"
        note = str(exc)
        raise
    finally:
        # Unconditional Bluetooth recovery guard (05-hardware iron rule)
        try:
            runner(adb_bin, chosen, ["shell", "am", "force-stop", ASTROBOX_PKG])
            steps_log.append("stopped:astrobox")
        except Exception:
            pass
        if mi_disabled:
            try:
                runner(adb_bin, chosen, ["shell", "pm", "enable", MI_HEALTH_PKG])
                steps_log.append("reenabled:com.mi.health")
            except Exception:
                pass
        try:
            runner(adb_bin, chosen, ["shell", "monkey", "-p", MI_HEALTH_PKG, "-c", "android.intent.category.LAUNCHER", "1"])
            steps_log.append("restarted:com.mi.health")
        except Exception:
            pass
        record_sideload_attempt(state_path, artifact=artifact, status=status, note=note)

    return {
        "ok": True,
        "status": status,
        "serial": chosen,
        "artifact": artifact,
        "remote_rpk": remote_rpk,
        "steps": steps_log,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Safe Bond-protected REDMI Watch 6 sideload orchestrator")
    ap.add_argument("--rpk", default="", help="Path to signed release .rpk")
    ap.add_argument("--state-path", default=str(DEFAULT_STATE_PATH))
    ap.add_argument("--adb", default="adb")
    ap.add_argument("--serial", default="")
    ap.add_argument("--cooldown-hours", type=float, default=DEFAULT_COOLDOWN_HOURS)
    ap.add_argument("--force-bypass-cooldown", action="store_true")
    ap.add_argument("--allow-disable-mi-health", action="store_true")
    ap.add_argument("--wait-install-sec", type=int, default=25)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--probe-sg7", action="store_true", help="Run read-only SG-7 phone/ADB/AstroBox probe")
    args = ap.parse_args()

    if args.probe_sg7:
        res = probe_sg7(args.adb, args.serial)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ready") else 1

    if not args.rpk:
        print("ERROR: --rpk is required unless --probe-sg7 is set", file=sys.stderr)
        return 2

    try:
        res = run_sideload(
            rpk_path=Path(args.rpk),
            state_path=Path(args.state_path),
            adb_bin=args.adb,
            serial=args.serial,
            cooldown_hours=args.cooldown_hours,
            force_bypass_cooldown=args.force_bypass_cooldown,
            allow_disable_mi_health=args.allow_disable_mi_health,
            wait_install_sec=args.wait_install_sec,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except SideloadGateError as exc:
        print(json.dumps({"ok": False, "gate_blocked": True, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
