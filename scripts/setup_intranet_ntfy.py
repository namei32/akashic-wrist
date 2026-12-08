#!/usr/bin/env python3
"""幂等初始化 WSL 本机内网 ntfy 服务配置、随机私有 topic、鉴权令牌与 systemd --user 单元。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

DATA_DIR = Path("/home/namei/.akashic/workspace/plugin-data/wrist-local")
NTFY_DATA_DIR = DATA_DIR / "ntfy-data"
CONFIG_JSON = DATA_DIR / "ntfy_config.json"
SERVER_YML = DATA_DIR / "ntfy-server.yml"
SOCKET_PATH = Path("/home/namei/.akashic/workspace/runtime/ntfy.sock")
NTFY_BIN = Path("/home/namei/.local/bin/ntfy")
SERVICE_FILE = Path.home() / ".config/systemd/user/akashic-wrist-ntfy.service"

BASE_URL = "http://100.98.48.39:2238"
LISTEN_HTTP = "127.0.0.1:12238"
CACHE_DURATION = "15m"
NTFY_USER = "akashic_wrist"


def write_0600(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    finally:
        if tmp.exists():
            tmp.unlink()


def ensure_setup() -> dict[str, object]:
    if not NTFY_BIN.exists():
        raise SystemExit(f"missing ntfy binary: {NTFY_BIN}")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    NTFY_DATA_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(NTFY_DATA_DIR, 0o700)
    SOCKET_PATH.parent.mkdir(parents=True, exist_ok=True)

    existing: dict[str, object] = {}
    if CONFIG_JSON.exists():
        try:
            existing = json.loads(CONFIG_JSON.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    topic = str(existing.get("topic") or f"chiu-{secrets.token_hex(8)}")
    token = str(existing.get("token") or f"tk_{secrets.token_hex(16)}")
    password = str(existing.get("_user_password") or secrets.token_hex(18))

    auth_file = NTFY_DATA_DIR / "user.db"
    cache_file = NTFY_DATA_DIR / "cache.db"

    # 1. 写 ntfy 服务端配置（只监听 127.0.0.1:12238 + runtime/ntfy.sock 0600，deny-all，15m 短缓存）
    yml = (
        f"base-url: \"{BASE_URL}\"\n"
        f"listen-http: \"{LISTEN_HTTP}\"\n"
        f"listen-unix: \"{SOCKET_PATH}\"\n"
        f"listen-unix-mode: 0600\n"
        f"cache-file: \"{cache_file}\"\n"
        f"cache-duration: \"{CACHE_DURATION}\"\n"
        f"auth-file: \"{auth_file}\"\n"
        f"auth-default-access: \"deny-all\"\n"
        f"behind-proxy: false\n"
        f"enable-login: true\n"
        f"enable-signup: false\n"
        f"enable-reservations: false\n"
        f"keepalive-interval: \"45s\"\n"
    )
    write_0600(SERVER_YML, yml)

    # 2. 写 systemd --user 单元（每次启动前清理残留 stale socket）
    unit = (
        "[Unit]\n"
        "Description=Akashic Wrist Intranet ntfy Server (127.0.0.1:12238 + runtime/ntfy.sock)\n"
        "After=network.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStartPre=/bin/rm -f {SOCKET_PATH}\n"
        f"ExecStart={NTFY_BIN} serve -c {SERVER_YML}\n"
        "Restart=always\n"
        "RestartSec=2\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )
    SERVICE_FILE.parent.mkdir(parents=True, exist_ok=True)
    SERVICE_FILE.write_text(unit, encoding="utf-8")

    # 若 user.db 尚未创建，先启动一次 ntfy 服务完成数据库建表
    if not auth_file.exists():
        import time
        svc_env = os.environ.copy()
        svc_env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        svc_env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{os.getuid()}/bus")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, env=svc_env)
        subprocess.run(["systemctl", "--user", "enable", "--now", "akashic-wrist-ntfy.service"], check=True, env=svc_env)
        for _ in range(30):
            if auth_file.exists():
                break
            time.sleep(0.2)
        if not auth_file.exists():
            raise RuntimeError(f"ntfy auth_file still missing after service start: {auth_file}")

    # 3. 幂等初始化用户、ACL 与静态 token（通过 NTFY_CONFIG_FILE 指定 server.yml）
    env = os.environ.copy()
    env["NTFY_CONFIG_FILE"] = str(SERVER_YML)
    env["NTFY_PASSWORD"] = password
    check_user = subprocess.run(
        [str(NTFY_BIN), "user", "list"],
        capture_output=True,
        text=True,
        env=env,
    )
    if NTFY_USER not in (check_user.stdout + check_user.stderr):
        subprocess.run(
            [str(NTFY_BIN), "user", "add", "--ignore-exists", NTFY_USER],
            check=True,
            env=env,
            capture_output=True,
            text=True,
        )
    subprocess.run(
        [str(NTFY_BIN), "access", NTFY_USER, topic, "rw"],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )

    # 确认或生成合法 ntfy tk_* 访问令牌
    if not existing.get("token"):
        tok_proc = subprocess.run(
            [str(NTFY_BIN), "token", "add", "--label", "akashic-wrist", NTFY_USER],
            check=True,
            env=env,
            capture_output=True,
            text=True,
        )
        parsed_token = ""
        for part in (tok_proc.stdout + " " + tok_proc.stderr).split():
            if part.startswith("tk_"):
                parsed_token = part.strip(".,;:\"'")
                break
        if not parsed_token:
            raise RuntimeError(f"failed to parse ntfy token from output: {tok_proc.stdout} {tok_proc.stderr}")
        token = parsed_token

    cfg = {
        "enabled": True,
        "base_url": BASE_URL,
        "socket_path": str(SOCKET_PATH),
        "topic": topic,
        "token": token,
        "title_prefix": "啾啾",
        "timeout_seconds": 2.5,
        "cache_duration": CACHE_DURATION,
        "user": NTFY_USER,
        "_user_password": password,
    }
    write_0600(CONFIG_JSON, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")

    return {
        "base_url": BASE_URL,
        "listen_http": LISTEN_HTTP,
        "socket_path": str(SOCKET_PATH),
        "topic": topic,
        "cache_duration": CACHE_DURATION,
        "service_file": str(SERVICE_FILE),
    }


if __name__ == "__main__":
    summary = ensure_setup()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
