#!/usr/bin/env python3
"""SG-1 服务端窄端点回显探针：验证红米 Watch 6 @system.fetch 的 HTTPS、POST 与 Bearer 头透传。

遵守 SEC-001：
- 随机生成的探针密钥以 0600 存储在 spikes/local/wrist_probe_token，并同步注入 git-ignored 的 local_secret.js；
- 控制台日志对 Authorization 头严格脱敏，仅输出校验结果、耗时与请求体摘要。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import struct
import zlib

TZ_CN = timezone(timedelta(hours=8))
SPIKES_DIR = Path(__file__).resolve().parent
LOCAL_DIR = SPIKES_DIR / "local"
TOKEN_PATH = LOCAL_DIR / "wrist_probe_token"
EVENTS_LOG_PATH = LOCAL_DIR / "probe_events.jsonl"
WATCH_APP_DIR = SPIKES_DIR / "watch-ping"
SECRET_JS_PATH = WATCH_APP_DIR / "src" / "common" / "local_secret.js"
ICON_PATH = WATCH_APP_DIR / "src" / "common" / "icon.png"


def ensure_probe_token(host_url: str) -> str:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    if TOKEN_PATH.exists():
        token = TOKEN_PATH.read_text(encoding="utf-8").strip()
    else:
        token = "wprobe_" + secrets.token_urlsafe(24)
        fd = os.open(TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.chmod(TOKEN_PATH, 0o600)
            handle.write(token + "\n")

    SECRET_JS_PATH.parent.mkdir(parents=True, exist_ok=True)
    base = host_url.rstrip("/")
    js_content = (
        "// 自动生成的本地探针配置（已加入 .gitignore，严禁入库）\n"
        f"export const PROBE_HEALTH_URL = {json.dumps(base + '/healthz')}\n"
        f"export const PROBE_WRIST_URL = {json.dumps(base + '/sprite/ping')}\n"
        f"export const PROBE_TOKEN = {json.dumps(token)}\n"
    )
    fd_js = os.open(SECRET_JS_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd_js, "w", encoding="utf-8") as handle:
        os.chmod(SECRET_JS_PATH, 0o600)
        handle.write(js_content)
    return token


def ensure_pixel_sprite_icon() -> None:
    """用标准库生成一张 96x96 像素风小精灵 PNG 图标，供 Vela manifest.json 打包使用。"""
    ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
    w, h = 96, 96
    rows: list[bytes] = []
    for y in range(h):
        row = bytearray([0])  # filter type 0
        for x in range(w):
            dx, dy = (x - 48) / 26.0, (y - 50) / 24.0
            in_body = (dx * dx + dy * dy <= 1.0) or (abs(dx) <= 0.88 and 0 <= dy <= 0.85)
            left_eye = (-0.42 <= dx <= -0.22) and (-0.22 <= dy <= 0.05)
            right_eye = (0.22 <= dx <= 0.42) and (-0.22 <= dy <= 0.05)
            cheek = (abs(abs(dx) - 0.52) <= 0.12) and (0.12 <= dy <= 0.24)
            if left_eye or right_eye:
                row.extend((18, 22, 28, 255))
            elif cheek and in_body:
                row.extend((255, 158, 138, 255))
            elif in_body:
                row.extend((134, 239, 195, 255))
            else:
                row.extend((12, 16, 22, 255))
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw_data = b"".join(rows)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw_data, 9))
        + chunk(b"IEND", b"")
    )
    ICON_PATH.write_bytes(png)


def _append_probe_event(record: dict[str, object]) -> None:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(EVENTS_LOG_PATH, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        os.chmod(EVENTS_LOG_PATH, 0o600)
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def make_handler(expected_token: str) -> type[BaseHTTPRequestHandler]:
    class ProbeHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, data: dict[str, object]) -> None:
            raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _check_auth(self) -> bool:
            auth = self.headers.get("Authorization", "")
            prefix = "Bearer "
            if not auth.startswith(prefix):
                return False
            return secrets.compare_digest(auth[len(prefix):].encode("utf-8"), expected_token.encode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            now = datetime.now(TZ_CN).isoformat(timespec="seconds")
            ua = self.headers.get("User-Agent", "-")
            if self.path.split("?", 1)[0] == "/healthz":
                print(f"[{now}] GET {self.path} healthz=ok ua={ua}")
                _append_probe_event({
                    "time": now,
                    "method": "GET",
                    "path": self.path,
                    "auth": "public_healthz",
                    "ua": ua,
                })
                self._send_json(200, {"status": "ready", "server_at": now})
                return
            authed = self._check_auth()
            print(f"[{now}] GET {self.path} auth={'ok' if authed else 'denied'} ua={ua}")
            _append_probe_event({
                "time": now,
                "method": "GET",
                "path": self.path,
                "auth": "ok" if authed else "denied",
                "ua": ua,
            })
            if not authed:
                self._send_json(401, {"code": "unauthorized", "message": "需要有效 wrist_token"})
                return
            self._send_json(200, {
                "ok": True,
                "server_at": now,
                "sprite": {"mood": "happy", "line": "手腕链路打通啦！小精灵已就位～"},
            })

        def do_POST(self) -> None:  # noqa: N802
            authed = self._check_auth()
            length = min(int(self.headers.get("Content-Length", "0") or 0), 8192)
            raw_body = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
            now = datetime.now(TZ_CN).isoformat(timespec="seconds")
            ua = self.headers.get("User-Agent", "-")
            print(
                f"[{now}] POST {self.path} auth={'ok' if authed else 'denied'} "
                f"bytes={length} ua={ua} body={raw_body[:160]}"
            )
            try:
                parsed = json.loads(raw_body)
            except ValueError:
                parsed = {}
            _append_probe_event({
                "time": now,
                "method": "POST",
                "path": self.path,
                "auth": "ok" if authed else "denied",
                "bytes": length,
                "ua": ua,
                "action_id": parsed.get("action_id", "") if isinstance(parsed, dict) else "",
                "bubble_id": parsed.get("bubble_id", "") if isinstance(parsed, dict) else "",
            })
            if not authed:
                self._send_json(401, {"code": "unauthorized", "message": "需要有效 wrist_token"})
                return
            self._send_json(200, {
                "ok": True,
                "server_at": now,
                "echo_action_id": parsed.get("action_id", "") if isinstance(parsed, dict) else "",
                "sprite": {"mood": "cheering", "line": "收到手腕气泡回执，Bearer 头透传成功！"},
            })

        def log_message(self, fmt: str, *args: object) -> None:
            return

    return ProbeHandler


def run_self_test() -> None:
    """启动一次性临时端口验证 /healthz 200、未授权 401 与有效 Bearer POST 200 回显。"""
    import threading
    import urllib.error
    import urllib.request

    token = ensure_probe_token("http://100.98.48.39:2237")
    ensure_pixel_sprite_icon()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(token))
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=3) as hresp:
            assert hresp.status == 200
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/sprite/ping", timeout=3)
            raise AssertionError("未携带凭证请求应当返回 401")
        except urllib.error.HTTPError as err:
            assert err.code == 401, err.code

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/sprite/ping",
            data=b'{"action_id":"self-test-1","bubble_id":"wave"}',
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["ok"] is True and body["echo_action_id"] == "self-test-1"
        print("[OK] SG-1 回显服务 /healthz 200、401 拦截与 Bearer POST 200 真实往返验证通过")
    finally:
        srv.shutdown()
        srv.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="SG-1 手腕窄端点回显探针")
    parser.add_argument("--host-url", default="http://100.98.48.39:2237", help="Tailnet IP 基地址（绕开手表公网 DNS NXDOMAIN）")
    parser.add_argument("--bind", default="127.0.0.1", help="本地监听地址")
    parser.add_argument("--port", type=int, default=2237, help="本地监听端口（配合 tailscale serve --tcp=2237）")
    parser.add_argument("--init-only", action="store_true", help="仅生成探针密钥、local_secret.js 与图标后退出")
    parser.add_argument("--self-test", action="store_true", help="启动临时端口验证 401 与 Bearer 200 往返")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return

    token = ensure_probe_token(args.host_url)
    ensure_pixel_sprite_icon()
    masked = f"{token[:9]}***{token[-4:]}"
    print(f"[OK] 探针配置与图标已生成（密钥脱敏：{masked}，权限 0600）")
    if args.init_only:
        return

    server = ThreadingHTTPServer((args.bind, args.port), make_handler(token))
    print(f"[SG-1] 监听 http://{args.bind}:{args.port} ，等待红米 Watch 6 请求... (Ctrl+C 停止)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
