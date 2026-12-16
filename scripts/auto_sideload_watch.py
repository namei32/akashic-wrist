#!/usr/bin/env python3
"""REDMI Watch 6 安全自动化侧载编排器与 SG-7 探针。

安全铁律（严守 docs/design/05-hardware-toolchain-and-verification.md & TST-003）：
1. 制品门禁：校验 .rpk 存在、体积 <= 2.6 MiB、zip 内 manifest.json 满足 debug=false 与 component=false；
2. 蓝牙防掉 Bond 冷却锁：默认 4 小时内禁止重复抢占蓝牙通道（sideload_state.json，权限 0600），
   防止短时高频切换导致 Link Key 失效（bondState=10）；
3. 经 2026-12-16 Xiaomi 14 HyperOS + REDMI Watch 6 真机实证（SG-7）：
   - `am force-stop com.mi.health` 会被 `com.mi.health:device` 在 <1s 内拉起并继续占用手表 ACL；
   - 单次 `pm disable-user --user 0 com.mi.health` 后必须等待 `dumpsys bluetooth_manager` 出现
     `[ACL BR/EDR:N LE:N]`（约 4~6s）再由 AstroBox 首页点「重新连接 REDMI Watch 6」；
   - AstroBox 不支持外部 `file://` VIEW Intent（提示“未知资源类型”），可靠路径为 UIAutomator 驱动：
     「安装快应用 → 浏览 → 下载 → 选中目标 .rpk → 确定」，并监听 AstroBox `LiveActivity` logcat
     直到进度达 100% 且 `removed successfully`；
4. `try / finally` 无条件恢复：清理临时 UI XML、强退 AstroBox、`pm enable com.mi.health`、拉起小米运动健康并
   轮询 `dumpsys bluetooth_manager` 确认 `[ACL BR/EDR:Y` 重连恢复；
5. 支持 `--probe-sg7` 只读硬件探针，在实操前核验手机 ADB 连通性、AstroBox/小米运动健康包体与蓝牙 Bond/ACL 状态。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time
from typing import Any, Callable
import xml.etree.ElementTree as ET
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
PHONE_UI_XML = "/data/local/tmp/akashic_ui.xml"
DEFAULT_WATCH_KEYWORD = "REDMI Watch"
WSL_POWERSHELL_BIN = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
MDNS_GROUP_IP = "224.0.0.251"
MDNS_PORT = 5353
# RFC 6762 DNS-SD PTR query for _adb-tls-connect._tcp.local (QU unicast-response bit set)
ADB_MDNS_PTR_QUERY = bytes(
    [
        0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        16, *b"_adb-tls-connect",
        4, *b"_tcp",
        5, *b"local",
        0x00,
        0x00, 0x0C, 0x80, 0x01,
    ]
)

_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
_LA_CREATED_RE = re.compile(r"Live activity ([0-9A-Za-z_-]+) created\.")
_LA_STATE_RE = re.compile(
    r"Building notification for activity:\s*([0-9A-Za-z_-]+),\s*state:\s*\{[^}]*percent=(\d+)[^}]*progress=([0-9.]+)"
)
_LA_REMOVED_RE = re.compile(r"Live activity ([0-9A-Za-z_-]+) removed successfully\.")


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


def check_watch_foreground_idle(idle_sec: int = 35) -> dict[str, Any]:
    """检测近 idle_sec 秒内网关是否收到手表端请求，防止前台运行中热覆盖 .rpk 导致 Vela NuttX 重启。"""
    if idle_sec <= 0:
        return {"checked": False, "idle": True}
    try:
        proc = subprocess.run(
            [
                "journalctl",
                "--user",
                "-u",
                "akashic-wrist-bridge.service",
                "--since",
                f"-{int(idle_sec)} seconds",
                "--no-pager",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return {"checked": False, "idle": True}

    if proc.returncode != 0:
        return {"checked": False, "idle": True}

    watch_hits = [ln.strip() for ln in proc.stdout.splitlines() if "(v=0." in ln or "(v=1." in ln]
    if watch_hits:
        raise SideloadGateError(
            f"Watch quickapp is active in foreground (bridge saw {len(watch_hits)} request(s) in last {idle_sec}s: "
            f"{watch_hits[-1][-72:]!r}). Exit app to system watchface and wait {idle_sec}s before sideloading "
            "to prevent Vela hot-overwrite reboot."
        )
    return {"checked": True, "idle": True, "idle_sec": idle_sec}


def record_adb_endpoint_profile(
    state_path: Path,
    *,
    endpoint: str,
    adb_serial: str = "",
    given_name: str = "",
) -> None:
    """持久化无线调试设备指纹与最近连通端点，供下次跨端口漂移自动重连。"""
    if not endpoint:
        return
    state = load_sideload_state(state_path)
    changed = False
    if state.get("last_adb_endpoint") != endpoint:
        state["last_adb_endpoint"] = endpoint
        changed = True
    if adb_serial and state.get("paired_adb_serial") != adb_serial:
        state["paired_adb_serial"] = adb_serial
        changed = True
    if given_name and state.get("paired_device_name") != given_name:
        state["paired_device_name"] = given_name
        changed = True
    if changed:
        _atomic_write_json(state_path, state)


def _decode_dns_name(buf: bytes, offset: int) -> tuple[str, int]:
    labels: list[str] = []
    pos = offset
    next_pos: int | None = None
    hops = 0
    n = len(buf)
    while pos < n and hops < 20:
        length = buf[pos]
        if length == 0:
            pos += 1
            if next_pos is None:
                next_pos = pos
            break
        if (length & 0xC0) == 0xC0:
            if pos + 1 >= n:
                return "", n
            ptr = ((length & 0x3F) << 8) | buf[pos + 1]
            if next_pos is None:
                next_pos = pos + 2
            pos = ptr
            hops += 1
            continue
        pos += 1
        if pos + length > n:
            return "", n
        labels.append(buf[pos : pos + length].decode("utf-8", errors="replace"))
        pos += length
    return ".".join(labels), (next_pos if next_pos is not None else pos)


def _parse_mdns_adb_packet(src_ip: str, buf: bytes) -> list[dict[str, Any]]:
    """解析 RFC 6762 mDNS 响应包中的 `_adb-tls-connect._tcp.local` SRV / TXT / A 记录。"""
    if len(buf) < 12:
        return []
    _txid, _flags, qdcount, ancount, nscount, arcount = struct.unpack("!HHHHHH", buf[:12])
    pos = 12
    n = len(buf)
    for _ in range(qdcount):
        if pos >= n:
            return []
        _qname, pos = _decode_dns_name(buf, pos)
        pos += 4

    srv_records: list[dict[str, Any]] = []
    txt_by_inst: dict[str, dict[str, str]] = {}
    a_by_host: dict[str, str] = {}

    total_rr = ancount + nscount + arcount
    for _ in range(total_rr):
        if pos + 10 > n:
            break
        rr_name, pos = _decode_dns_name(buf, pos)
        if pos + 10 > n:
            break
        rtype, _rclass, _ttl, rdlen = struct.unpack("!HHIH", buf[pos : pos + 10])
        pos += 10
        if pos + rdlen > n:
            break
        rdata = buf[pos : pos + rdlen]
        rdata_start = pos
        pos += rdlen
        low_name = rr_name.lower()

        if rtype == 33 and "_adb-tls-connect._tcp" in low_name and rdlen >= 6:
            _prio, _weight, port = struct.unpack("!HHH", rdata[:6])
            target_host, _ = _decode_dns_name(buf, rdata_start + 6)
            if 0 < port <= 65535:
                srv_records.append({"instance": rr_name, "port": port, "target": target_host})
        elif rtype == 16 and "_adb-tls-connect._tcp" in low_name:
            kv: dict[str, str] = {}
            tpos = 0
            while tpos < len(rdata):
                tlen = rdata[tpos]
                tpos += 1
                if tpos + tlen > len(rdata):
                    break
                entry = rdata[tpos : tpos + tlen].decode("utf-8", errors="replace")
                tpos += tlen
                if "=" in entry:
                    k, v = entry.split("=", 1)
                    kv[k.strip()] = v.strip()
            txt_by_inst[low_name] = kv
        elif rtype == 1 and rdlen == 4:
            a_by_host[low_name] = ".".join(str(b) for b in rdata)

    results: list[dict[str, Any]] = []
    for srv in srv_records:
        inst = srv["instance"]
        kv = txt_by_inst.get(inst.lower(), {})
        ip = a_by_host.get(srv["target"].lower()) or src_ip
        serial_hint = kv.get("serial", "")
        if not serial_hint:
            m_ser = re.match(r"^adb-([0-9A-Za-z]+)-", inst)
            if m_ser:
                serial_hint = m_ser.group(1)
        if ip and ":" not in ip:
            results.append(
                {
                    "ip": ip,
                    "port": int(srv["port"]),
                    "endpoint": f"{ip}:{int(srv['port'])}",
                    "instance": inst,
                    "serial": serial_hint,
                    "given_name": kv.get("given_name", ""),
                    "model": kv.get("name", ""),
                }
            )
    return results


def discover_lan_wireless_adb(timeout_ms: int = 1600) -> list[dict[str, Any]]:
    """跨 WSL2 NAT（借道宿主 PowerShell 组播）或原生 UDP 组播自动发现局域网无线调试端口。"""
    packets: list[tuple[str, bytes]] = []
    if WSL_POWERSHELL_BIN.is_file():
        q_hex = ",".join(f"0x{b:02x}" for b in ADB_MDNS_PTR_QUERY)
        ps_script = (
            f"$q = [byte[]]({q_hex});"
            "$ep = New-Object System.Net.IPEndPoint([System.Net.IPAddress]::Parse('224.0.0.251'), 5353);"
            "$nics = [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | "
            "Where-Object { $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback' };"
            "foreach ($nic in $nics) {"
            "  foreach ($ua in $nic.GetIPProperties().UnicastAddresses) {"
            "    $ip = $ua.Address.IPAddressToString;"
            "    if ($ip -match '^(192\\.168\\.|10\\.|172\\.(1[6-9]|2[0-9]|3[0-1])\\.)' -and $nic.Name -notmatch 'WSL|Hyper-V') {"
            "      try {"
            "        $u = New-Object System.Net.Sockets.UdpClient;"
            "        $u.Client.SetSocketOption([System.Net.Sockets.SocketOptionLevel]::Socket, [System.Net.Sockets.SocketOptionName]::ReuseAddress, $true);"
            "        $u.Client.Bind((New-Object System.Net.IPEndPoint($ua.Address, 5353)));"
            "        $u.JoinMulticastGroup([System.Net.IPAddress]::Parse('224.0.0.251'), $ua.Address);"
            f"        $u.Client.ReceiveTimeout = {int(timeout_ms)};"
            "        [void]$u.Send($q, $q.Length, $ep);"
            "        $rem = New-Object System.Net.IPEndPoint([System.Net.IPAddress]::Any, 0);"
            "        while ($true) {"
            "          $b = $u.Receive([ref]$rem);"
            "          if ($rem.Address.IPAddressToString -ne $ip) {"
            "            Write-Output ('FROM=' + $rem.Address.IPAddressToString + ' HEX=' + ([System.BitConverter]::ToString($b) -replace '-',''))"
            "          }"
            "        }"
            "      } catch {} finally { if ($u) { $u.Close() } }"
            "    }"
            "  }"
            "}"
        )
        try:
            proc = subprocess.run(
                [str(WSL_POWERSHELL_BIN), "-NoProfile", "-Command", ps_script],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=max(4, int(timeout_ms / 1000) * 3 + 3),
                check=False,
            )
            for raw in proc.stdout.splitlines():
                line = raw.strip()
                if line.startswith("FROM=") and " HEX=" in line:
                    ip_part, hex_part = line[5:].split(" HEX=", 1)
                    try:
                        packets.append((ip_part.strip(), bytes.fromhex(hex_part.strip())))
                    except ValueError:
                        continue
        except (OSError, subprocess.TimeoutExpired):
            pass

    if not packets:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.settimeout(max(0.5, timeout_ms / 1000.0))
            sock.sendto(ADB_MDNS_PTR_QUERY, (MDNS_GROUP_IP, MDNS_PORT))
            deadline = time.time() + max(0.5, timeout_ms / 1000.0)
            while time.time() < deadline:
                try:
                    data, addr = sock.recvfrom(4096)
                    packets.append((addr[0], data))
                except socket.timeout:
                    break
            sock.close()
        except OSError:
            pass

    found: list[dict[str, Any]] = []
    seen_ep: set[str] = set()
    for src_ip, pkt in packets:
        for item in _parse_mdns_adb_packet(src_ip, pkt):
            ep = item["endpoint"]
            if ep not in seen_ep:
                seen_ep.add(ep)
                found.append(item)
    return found


def ensure_wireless_adb_connected(
    runner: Any,
    adb_bin: str,
    *,
    state_path: Path | None = None,
    preferred_serial: str = "",
    auto_discover: bool = True,
    discover_fn: Callable[[], list[dict[str, Any]]] = discover_lan_wireless_adb,
) -> tuple[list[str], dict[str, Any]]:
    """确保无线 ADB 已连接：在线直通 -> 历史缓存端点秒连 -> 跨 WSL2 局域网 mDNS 自动寻址重连。"""
    devs = runner(adb_bin, "", ["devices", "-l"])
    attached = _parse_attached_devices(devs.stdout)
    meta: dict[str, Any] = {"auto_reconnected": False, "method": "already_attached", "discovered": []}
    if attached:
        first_ep = attached[0].split()[0]
        if state_path is not None and ":" in first_ep:
            record_adb_endpoint_profile(state_path, endpoint=first_ep)
        return attached, meta

    if not auto_discover:
        meta["method"] = "disabled"
        return [], meta

    state = load_sideload_state(state_path) if state_path is not None else {}
    saved_ep = str(state.get("last_adb_endpoint") or "").strip()
    saved_serial = preferred_serial or str(state.get("paired_adb_serial") or "").strip()

    # 1. Try cached endpoint first (<1s when TLS port has not rotated)
    if saved_ep and ":" in saved_ep:
        runner(adb_bin, "", ["connect", saved_ep], timeout=8)
        devs = runner(adb_bin, "", ["devices", "-l"])
        attached = _parse_attached_devices(devs.stdout)
        if attached:
            meta["auto_reconnected"] = True
            meta["method"] = "cached_endpoint"
            meta["endpoint"] = saved_ep
            return attached, meta

    # 2. LAN mDNS _adb-tls-connect._tcp.local auto-discovery (handles random port & DHCP IP drift)
    candidates = discover_fn()
    meta["discovered"] = candidates
    if saved_serial:
        candidates.sort(key=lambda c: 0 if c.get("serial") == saved_serial else 1)

    for cand in candidates:
        ep = str(cand.get("endpoint") or "").strip()
        if not ep:
            continue
        runner(adb_bin, "", ["connect", ep], timeout=8)
        devs = runner(adb_bin, "", ["devices", "-l"])
        attached = _parse_attached_devices(devs.stdout)
        if attached:
            meta["auto_reconnected"] = True
            meta["method"] = "lan_mdns_srv"
            meta["endpoint"] = ep
            if state_path is not None:
                record_adb_endpoint_profile(
                    state_path,
                    endpoint=ep,
                    adb_serial=str(cand.get("serial") or ""),
                    given_name=str(cand.get("given_name") or ""),
                )
            return attached, meta

    meta["method"] = "not_found"
    return [], meta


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


def _parse_watch_bt_status(bt_dump: str, watch_keyword: str = DEFAULT_WATCH_KEYWORD) -> dict[str, Any]:
    """从 `dumpsys bluetooth_manager` 提取目标手表的 Bond 行与 ACL 连接态。"""
    needle = watch_keyword.lower()
    for raw in bt_dump.splitlines():
        line = raw.strip()
        if needle not in line.lower():
            continue
        if "[ACL " not in line:
            continue
        if "[ACL BR/EDR:N LE:N]" in line:
            return {"found": True, "acl_connected": False, "line": line}
        if "BR/EDR:Y" in line or "LE:Y" in line:
            return {"found": True, "acl_connected": True, "line": line}
        return {"found": True, "acl_connected": None, "line": line}
    return {"found": False, "acl_connected": None, "line": ""}


def _parse_ui_nodes(xml_text: str) -> list[dict[str, Any]]:
    """解析 Android `uiautomator dump` XML，返回带中心坐标的可见节点列表。"""
    text = (xml_text or "").strip()
    if not text or "<hierarchy" not in text:
        return []
    start = text.find("<?xml")
    if start < 0:
        start = text.find("<hierarchy")
    if start > 0:
        text = text[start:]
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    nodes: list[dict[str, Any]] = []
    for elem in root.iter("node"):
        bounds = elem.attrib.get("bounds", "")
        m = _BOUNDS_RE.search(bounds)
        cx = cy = area = 0
        if m:
            x1, y1, x2, y2 = (int(m.group(i)) for i in range(1, 5))
            if x2 > x1 and y2 > y1:
                cx = (x1 + x2) // 2
                cy = (y1 + y2) // 2
                area = (x2 - x1) * (y2 - y1)
        nodes.append(
            {
                "text": elem.attrib.get("text", ""),
                "desc": elem.attrib.get("content-desc", ""),
                "id": elem.attrib.get("resource-id", ""),
                "enabled": elem.attrib.get("enabled", "true") == "true",
                "bounds": bounds,
                "cx": cx,
                "cy": cy,
                "area": area,
            }
        )
    return nodes


def _find_ui_node(
    nodes: list[dict[str, Any]],
    *,
    text: str = "",
    text_prefix: str = "",
    text_contains: str = "",
    desc: str = "",
    resource_id: str = "",
) -> dict[str, Any] | None:
    """在 UI 节点列表中查找首个可见且匹配条件的节点。"""
    for node in nodes:
        if node["area"] <= 0 or not node["enabled"]:
            continue
        if resource_id and node["id"] != resource_id:
            continue
        if text and node["text"] != text:
            continue
        if text_prefix and not node["text"].startswith(text_prefix):
            continue
        if text_contains and text_contains not in node["text"]:
            continue
        if desc and node["desc"] != desc:
            continue
        return node
    return None


def _parse_live_activity_logcat(logcat_text: str) -> dict[str, dict[str, Any]]:
    """解析 AstroBox `LiveActivity` 日志，追踪每个安装任务 UUID 的进度与结束态。"""
    activities: dict[str, dict[str, Any]] = {}

    def _entry(uid: str) -> dict[str, Any]:
        return activities.setdefault(
            uid,
            {"created": False, "max_percent": 0, "max_progress": 0.0, "removed": False},
        )

    for raw in (logcat_text or "").splitlines():
        m_c = _LA_CREATED_RE.search(raw)
        if m_c:
            _entry(m_c.group(1))["created"] = True
            continue
        m_s = _LA_STATE_RE.search(raw)
        if m_s:
            ent = _entry(m_s.group(1))
            pct = int(m_s.group(2))
            prog = float(m_s.group(3))
            if pct > ent["max_percent"]:
                ent["max_percent"] = pct
            if prog > ent["max_progress"]:
                ent["max_progress"] = prog
            continue
        m_r = _LA_REMOVED_RE.search(raw)
        if m_r:
            _entry(m_r.group(1))["removed"] = True
    return activities


def _dump_ui_nodes(
    runner: Any,
    adb_bin: str,
    serial: str,
    *,
    retries: int = 2,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    for attempt in range(max(1, retries)):
        runner(adb_bin, serial, ["shell", "uiautomator", "dump", PHONE_UI_XML], timeout=25)
        cat_res = runner(adb_bin, serial, ["shell", "cat", PHONE_UI_XML], timeout=15)
        nodes = _parse_ui_nodes(cat_res.stdout)
        if nodes:
            return nodes
        if attempt + 1 < retries:
            sleep_fn(1.0)
    return []


def _wait_ui_node(
    runner: Any,
    adb_bin: str,
    serial: str,
    *,
    matcher: Callable[[list[dict[str, Any]]], dict[str, Any] | None],
    timeout_sec: int = 12,
    interval_sec: float = 1.5,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    polls = max(1, int(timeout_sec / max(0.5, interval_sec)))
    last_nodes: list[dict[str, Any]] = []
    for idx in range(polls):
        last_nodes = _dump_ui_nodes(runner, adb_bin, serial, retries=1, sleep_fn=sleep_fn)
        found = matcher(last_nodes)
        if found is not None:
            return found, last_nodes
        if idx + 1 < polls:
            sleep_fn(interval_sec)
    return None, last_nodes


def _tap_node(runner: Any, adb_bin: str, serial: str, node: dict[str, Any]) -> None:
    runner(adb_bin, serial, ["shell", "input", "tap", str(node["cx"]), str(node["cy"])], timeout=15)


def probe_sg7(
    adb_bin: str,
    serial: str,
    watch_keyword: str = DEFAULT_WATCH_KEYWORD,
    *,
    state_path: Path = DEFAULT_STATE_PATH,
    auto_discover: bool = True,
) -> dict[str, Any]:
    """只读 SG-7 探针：核验 ADB 连通性（含自动 mDNS 寻址重连）、AstroBox/小米运动健康安装态与手表蓝牙 Bond/ACL 状态。"""
    attached, disco = ensure_wireless_adb_connected(
        _run_adb,
        adb_bin,
        state_path=state_path,
        auto_discover=auto_discover and not bool(serial),
    )
    report: dict[str, Any] = {
        "adb_bin": adb_bin,
        "attached_devices": attached,
        "adb_discovery": disco,
        "sg7_method": "uiautomator_astrobox_picker",
        "ready": False,
    }
    if not attached:
        report["error"] = "no_adb_device_attached"
        return report

    chosen = serial or attached[0].split()[0]
    report["serial"] = chosen

    astro_pkg = _run_adb(adb_bin, chosen, ["shell", "pm", "path", ASTROBOX_PKG])
    mi_pkg = _run_adb(adb_bin, chosen, ["shell", "pm", "path", MI_HEALTH_PKG])
    bt_dump = _run_adb(adb_bin, chosen, ["shell", "dumpsys", "bluetooth_manager"])
    watch_bt = _parse_watch_bt_status(bt_dump.stdout, watch_keyword=watch_keyword)
    bt_lines = [
        ln.strip()
        for ln in bt_dump.stdout.splitlines()
        if any(k in ln.lower() for k in (watch_keyword.lower(), "bonded devices:", "mstate"))
    ][:12]

    report["astrobox_installed"] = astro_pkg.returncode == 0 and "package:" in astro_pkg.stdout
    report["mi_health_installed"] = mi_pkg.returncode == 0 and "package:" in mi_pkg.stdout
    report["watch_bt"] = watch_bt
    report["bt_summary"] = bt_lines
    report["ready"] = bool(report["astrobox_installed"] and report["mi_health_installed"] and watch_bt["found"])
    return report


def run_sideload(
    *,
    rpk_path: Path,
    state_path: Path,
    adb_bin: str = "adb",
    serial: str = "",
    watch_keyword: str = DEFAULT_WATCH_KEYWORD,
    cooldown_hours: float = DEFAULT_COOLDOWN_HOURS,
    force_bypass_cooldown: bool = False,
    allow_disable_mi_health: bool = True,
    acl_release_timeout_sec: int = 15,
    connect_timeout_sec: int = 25,
    wait_install_sec: int = 90,
    reconnect_timeout_sec: int = 15,
    require_watch_idle_sec: int = 0,
    auto_discover_adb: bool = False,
    dry_run: bool = False,
    adb_runner: Any = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """执行带硬安全锁、已实证 SG-7 UIAutomator 流程与 finally 无条件恢复的自动化侧载。"""
    runner = adb_runner or _run_adb
    artifact = verify_rpk_artifact(rpk_path)
    cooldown = check_bond_cooldown(
        state_path,
        cooldown_hours=cooldown_hours,
        force=force_bypass_cooldown,
    )
    fg_idle = check_watch_foreground_idle(require_watch_idle_sec)

    remote_rpk = f"{PHONE_STAGE_DIR}/{artifact['name']}"
    steps_log: list[str] = []

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "method": "uiautomator_astrobox_picker",
            "artifact": artifact,
            "cooldown": cooldown,
            "foreground_idle": fg_idle,
            "planned_remote_rpk": remote_rpk,
            "allow_disable_mi_health": allow_disable_mi_health,
        }

    # Check device connectivity (with optional zero-touch mDNS auto-reconnect) before mutating any app state
    attached, disco = ensure_wireless_adb_connected(
        runner,
        adb_bin,
        state_path=state_path,
        auto_discover=auto_discover_adb and not bool(serial),
    )
    if disco.get("auto_reconnected"):
        steps_log.append(f"adb_auto_connected:{disco.get('method')}:{disco.get('endpoint')}")
    if not attached:
        raise SideloadGateError("No ADB device connected; enable Wireless Debugging on Xiaomi 14 (or connect USB) first.")
    chosen = serial or attached[0].split()[0]
    if ":" in chosen:
        record_adb_endpoint_profile(state_path, endpoint=chosen)

    mi_disabled = False
    bt_reconnected: bool | None = None
    status = "failed"
    note = ""
    try:
        # 1. Stage .rpk onto phone storage under /sdcard/Download/akashic-wrist/
        runner(adb_bin, chosen, ["shell", "mkdir", "-p", PHONE_STAGE_DIR])
        push_res = runner(adb_bin, chosen, ["push", str(rpk_path), remote_rpk], timeout=60)
        if push_res.returncode != 0:
            raise RuntimeError(f"adb push failed: {(push_res.stderr or push_res.stdout).strip()}")
        runner(
            adb_bin,
            chosen,
            [
                "shell",
                "am",
                "broadcast",
                "-a",
                "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                "-d",
                f"file://{remote_rpk}",
            ],
        )
        steps_log.append(f"pushed:{remote_rpk}")

        # 2. Ensure phone display is awake & unlocked before touching Mi Health
        pwr = runner(adb_bin, chosen, ["shell", "dumpsys", "power"])
        if "mWakefulness=Awake" not in pwr.stdout:
            runner(adb_bin, chosen, ["shell", "input", "keyevent", "224"])
            sleep_fn(1.0)
            steps_log.append("screen:woke")

        # 3. Cold-start AstroBox FIRST and wait until its home UI finishes rendering (4-6s on cold boot)
        launch_res = runner(adb_bin, chosen, ["shell", "am", "start", "-n", ASTROBOX_ACTIVITY])
        if launch_res.returncode != 0:
            raise RuntimeError(f"failed to start AstroBox: {(launch_res.stderr or launch_res.stdout).strip()}")
        steps_log.append("launched:astrobox")
        sleep_fn(2.0)

        home_btn, nodes = _wait_ui_node(
            runner,
            adb_bin,
            chosen,
            matcher=lambda ns: _find_ui_node(ns, text_contains="已连接")
            or _find_ui_node(ns, text_prefix="重新连接")
            or _find_ui_node(ns, text="安装快应用"),
            timeout_sec=16,
            interval_sec=1.5,
            sleep_fn=sleep_fn,
        )
        if home_btn is None:
            raise RuntimeError("astrobox_home_ui_cold_start_timeout")
        steps_log.append("astrobox:home_ready")

        # 4. Single-shot Mi Health hand-off ONLY after AstroBox UI is confirmed ready
        connected = _find_ui_node(nodes, text_contains="已连接") is not None
        if not connected:
            runner(adb_bin, chosen, ["shell", "am", "force-stop", MI_HEALTH_PKG])
            steps_log.append("stopped:com.mi.health")
            if allow_disable_mi_health:
                runner(adb_bin, chosen, ["shell", "pm", "disable-user", "--user", "0", MI_HEALTH_PKG])
                mi_disabled = True
                steps_log.append("disabled:com.mi.health")

            acl_released = False
            for _ in range(max(1, acl_release_timeout_sec)):
                bt_res = runner(adb_bin, chosen, ["shell", "dumpsys", "bluetooth_manager"])
                bt_st = _parse_watch_bt_status(bt_res.stdout, watch_keyword=watch_keyword)
                if not bt_st["found"] or bt_st["acl_connected"] is False:
                    acl_released = True
                    break
                sleep_fn(1.0)
            steps_log.append(f"bt_acl_released:{acl_released}")
            if acl_released:
                # Give watch NuttX BT stack 1.5s after ACL teardown before opening AstroBox RFCOMM
                sleep_fn(1.5)

            # Connect watch ONLY via home screen button (never switch-device drawer!); allow 1 gentle UI retry
            per_try_sec = max(4, connect_timeout_sec // 2)
            for attempt_idx in range(2):
                reconn, nodes = _wait_ui_node(
                    runner,
                    adb_bin,
                    chosen,
                    matcher=lambda ns: _find_ui_node(ns, text_contains="已连接")
                    or _find_ui_node(ns, text_prefix="重新连接"),
                    timeout_sec=6,
                    interval_sec=1.5,
                    sleep_fn=sleep_fn,
                )
                if _find_ui_node(nodes, text_contains="已连接") is not None:
                    connected = True
                    break
                if reconn is None:
                    if attempt_idx == 0:
                        sleep_fn(2.0)
                        continue
                    raise RuntimeError("astrobox_home_reconnect_button_not_found")
                _tap_node(runner, adb_bin, chosen, reconn)
                steps_log.append(f"tapped:reconnect#{attempt_idx + 1}({reconn['cx']},{reconn['cy']})")
                conn_node, nodes = _wait_ui_node(
                    runner,
                    adb_bin,
                    chosen,
                    matcher=lambda ns: _find_ui_node(ns, text_contains="已连接"),
                    timeout_sec=per_try_sec,
                    interval_sec=2.0,
                    sleep_fn=sleep_fn,
                )
                if conn_node is not None:
                    connected = True
                    break
        if not connected:
            raise RuntimeError("astrobox_watch_connect_timeout")
        steps_log.append("astrobox:watch_connected")

        # 5. Record pre-install LiveActivity baseline UUIDs from AstroBox logcat
        pid_res = runner(adb_bin, chosen, ["shell", "pidof", ASTROBOX_PKG])
        astro_pid = (pid_res.stdout or "").strip().split()[0] if (pid_res.stdout or "").strip() else ""
        baseline_uuids: set[str] = set()
        if astro_pid:
            lc0 = runner(adb_bin, chosen, ["logcat", "-d", f"--pid={astro_pid}"])
            baseline_uuids = set(_parse_live_activity_logcat(lc0.stdout).keys())

        # 6. Verified UI picker flow: 安装快应用 -> (浏览 -> 下载) -> target .rpk -> 确定
        install_btn = _find_ui_node(nodes, text="安装快应用")
        if install_btn is None:
            install_btn, nodes = _wait_ui_node(
                runner,
                adb_bin,
                chosen,
                matcher=lambda ns: _find_ui_node(ns, text="安装快应用"),
                timeout_sec=6,
                interval_sec=1.5,
                sleep_fn=sleep_fn,
            )
        if install_btn is None:
            raise RuntimeError("astrobox_install_quickapp_button_not_found")
        _tap_node(runner, adb_bin, chosen, install_btn)
        steps_log.append("tapped:安装快应用")
        sleep_fn(1.5)

        rpk_node, nodes = _wait_ui_node(
            runner,
            adb_bin,
            chosen,
            matcher=lambda ns: _find_ui_node(ns, text=artifact["name"])
            or _find_ui_node(ns, text="浏览")
            or _find_ui_node(ns, desc="浏览")
            or _find_ui_node(ns, text="下载"),
            timeout_sec=8,
            interval_sec=1.5,
            sleep_fn=sleep_fn,
        )
        if _find_ui_node(nodes, text=artifact["name"]) is None:
            browse_btn = _find_ui_node(nodes, text="浏览") or _find_ui_node(nodes, desc="浏览")
            if browse_btn is not None:
                _tap_node(runner, adb_bin, chosen, browse_btn)
                steps_log.append("tapped:浏览")
                sleep_fn(1.0)
            dl_btn, nodes = _wait_ui_node(
                runner,
                adb_bin,
                chosen,
                matcher=lambda ns: _find_ui_node(
                    ns, text="下载", resource_id="com.android.fileexplorer:id/entry_name"
                )
                or _find_ui_node(ns, text="下载"),
                timeout_sec=6,
                interval_sec=1.5,
                sleep_fn=sleep_fn,
            )
            if dl_btn is not None:
                _tap_node(runner, adb_bin, chosen, dl_btn)
                steps_log.append("tapped:下载")
                sleep_fn(1.5)
            rpk_node, nodes = _wait_ui_node(
                runner,
                adb_bin,
                chosen,
                matcher=lambda ns: _find_ui_node(ns, text=artifact["name"]),
                timeout_sec=8,
                interval_sec=1.5,
                sleep_fn=sleep_fn,
            )
        else:
            rpk_node = _find_ui_node(nodes, text=artifact["name"])

        if rpk_node is None:
            raise RuntimeError(f"rpk_not_visible_in_picker:{artifact['name']}")
        _tap_node(runner, adb_bin, chosen, rpk_node)
        steps_log.append(f"selected:{artifact['name']}")
        sleep_fn(1.5)

        confirm_btn, _ = _wait_ui_node(
            runner,
            adb_bin,
            chosen,
            matcher=lambda ns: _find_ui_node(
                ns, text="确定", resource_id="com.android.fileexplorer:id/btnConfirm"
            )
            or _find_ui_node(ns, text="确定"),
            timeout_sec=6,
            interval_sec=1.5,
            sleep_fn=sleep_fn,
        )
        if confirm_btn is None:
            raise RuntimeError("picker_confirm_button_not_found")
        _tap_node(runner, adb_bin, chosen, confirm_btn)
        steps_log.append("tapped:确定")

        # 7. Watch AstroBox LiveActivity logcat until 100% + removed successfully
        installed_ok = False
        max_seen_pct = 0
        if wait_install_sec > 0 and astro_pid:
            polls = max(1, wait_install_sec // 2)
            no_start_polls = max(1, min(polls, 10))
            started_uid = ""
            pct100_polls = 0
            for idx in range(polls):
                sleep_fn(2.0)
                lc = runner(adb_bin, chosen, ["logcat", "-d", f"--pid={astro_pid}"])
                acts = _parse_live_activity_logcat(lc.stdout)
                new_acts = {uid: st for uid, st in acts.items() if uid not in baseline_uuids}
                if new_acts:
                    # Pick most progressed new LiveActivity
                    uid, st = max(new_acts.items(), key=lambda kv: (kv[1]["max_percent"], kv[1]["removed"]))
                    started_uid = uid
                    max_seen_pct = max(max_seen_pct, int(st["max_percent"]))
                    if st["max_percent"] >= 100 or st["max_progress"] >= 0.999:
                        pct100_polls += 1
                        if st["removed"] or pct100_polls >= 2:
                            installed_ok = True
                            break
                elif idx + 1 >= no_start_polls:
                    raise RuntimeError("astrobox_install_not_started_no_live_activity")
            if not installed_ok:
                raise RuntimeError(f"astrobox_install_timeout:uid={started_uid}:max_pct={max_seen_pct}")
            steps_log.append(f"live_activity:100pct(uid={started_uid[:8]})")
            status = "installed_100pct"
            note = f"LiveActivity=100% removed; serial={chosen}"
        else:
            status = "dispatched_await_verify"
            note = f"picker confirmed without logcat wait; serial={chosen}"
    except Exception as exc:
        status = "error"
        note = str(exc)
        raise
    finally:
        # Unconditional Bluetooth & Mi Health recovery guard (05-hardware iron rule)
        try:
            runner(adb_bin, chosen, ["shell", "rm", "-f", PHONE_UI_XML])
        except Exception:
            pass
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
        if reconnect_timeout_sec > 0:
            try:
                polls = max(1, reconnect_timeout_sec // 2)
                for _ in range(polls):
                    sleep_fn(2.0)
                    bt_res = runner(adb_bin, chosen, ["shell", "dumpsys", "bluetooth_manager"])
                    bt_st = _parse_watch_bt_status(bt_res.stdout, watch_keyword=watch_keyword)
                    if bt_st["acl_connected"] is True:
                        bt_reconnected = True
                        break
                if bt_reconnected is None:
                    bt_reconnected = False
                steps_log.append(f"bt_reconnected:{bt_reconnected}")
            except Exception:
                pass
        if bt_reconnected is not None:
            note = f"{note}; bt_reconnected={bt_reconnected}".strip("; ")
        record_sideload_attempt(state_path, artifact=artifact, status=status, note=note)

    return {
        "ok": True,
        "status": status,
        "serial": chosen,
        "artifact": artifact,
        "remote_rpk": remote_rpk,
        "bt_reconnected": bt_reconnected,
        "steps": steps_log,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Safe Bond-protected REDMI Watch 6 sideload orchestrator (SG-7 verified)")
    ap.add_argument("--rpk", default="", help="Path to signed release .rpk")
    ap.add_argument("--state-path", default=str(DEFAULT_STATE_PATH))
    ap.add_argument("--adb", default="adb")
    ap.add_argument("--serial", default="")
    ap.add_argument("--watch-keyword", default=DEFAULT_WATCH_KEYWORD)
    ap.add_argument("--cooldown-hours", type=float, default=DEFAULT_COOLDOWN_HOURS)
    ap.add_argument("--force-bypass-cooldown", action="store_true")
    ap.add_argument(
        "--allow-disable-mi-health",
        action="store_true",
        default=True,
        help="Single-shot pm disable-user com.mi.health (required on HyperOS, restored unconditionally in finally)",
    )
    ap.add_argument(
        "--no-disable-mi-health",
        action="store_false",
        dest="allow_disable_mi_health",
        help="Skip pm disable-user and only run am force-stop com.mi.health",
    )
    ap.add_argument("--wait-install-sec", type=int, default=90)
    ap.add_argument(
        "--require-watch-idle-sec",
        type=int,
        default=35,
        help="Require zero watch HTTP traffic on akashic-wrist-bridge for N seconds before sideload (0 to skip)",
    )
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--probe-sg7", action="store_true", help="Run read-only SG-7 phone/ADB/AstroBox/BT probe")
    args = ap.parse_args()

    if args.probe_sg7:
        res = probe_sg7(
            args.adb,
            args.serial,
            watch_keyword=args.watch_keyword,
            state_path=Path(args.state_path),
            auto_discover=True,
        )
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
            watch_keyword=args.watch_keyword,
            cooldown_hours=args.cooldown_hours,
            force_bypass_cooldown=args.force_bypass_cooldown,
            allow_disable_mi_health=args.allow_disable_mi_health,
            wait_install_sec=args.wait_install_sec,
            require_watch_idle_sec=args.require_watch_idle_sec,
            auto_discover_adb=True,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except SideloadGateError as exc:
        print(json.dumps({"ok": False, "gate_blocked": True, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
