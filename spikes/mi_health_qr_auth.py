#!/usr/bin/env python3
"""小米健康云 (sid=miothealth) 官方扫码登录 + 自动 0600 落盘 + SG-2 脱敏探测。"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

CST = timezone(timedelta(hours=8))
PAGES_DIR = Path("/home/namei/.akashic/workspace/plugin-data/computer-release/state/pages/mi-health-qr")
PLUGIN_CRED_PATH = Path("/home/namei/.akashic/workspace/plugin-data/mi_health-local/mi_health_cred.json")
SPIKE_CRED_PATH = Path("/home/namei/akashic-wrist/spikes/local/mi_credentials.json")
REPORT_PATH = Path("/home/namei/akashic-wrist/spikes/local/sg2_probe_report.json")
PROBE_SCRIPT = Path("/home/namei/akashic-wrist/spikes/mi_health_probe.py")


def strip_prefix(raw: str) -> dict:
    body = raw[11:] if raw.startswith("&&&START&&&") else raw
    data = json.loads(body)
    if not isinstance(data, dict):
        raise RuntimeError("响应不是 JSON 对象")
    return data


def save_0600(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".mi_cred.", dir=str(path.parent))
    try:
        os.chmod(tmp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def mask(s: str) -> str:
    if len(s) <= 4:
        return "***"
    return f"{s[:2]}***{s[-2:]}"


def main() -> int:
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    params = urllib.parse.urlencode(
        {
            "_group": "DEFAULT",
            "_qrsize": "280",
            "qs": "?sid=miothealth&_json=true",
            "bizDeviceType": "",
            "callback": "https://sts-hlth.io.mi.com/healthapp/sts",
            "_hasLogo": "false",
            "theme": "",
            "sid": "miothealth",
            "needTheme": "false",
            "showActiveX": "false",
            "serviceParam": '{"checkSafePhone":false,"checkSafeAddress":false,"lsrp_score":0.0}',
            "_locale": "zh_CN",
            "_json": "true",
        }
    )
    init_url = "https://account.xiaomi.com/longPolling/loginUrl?" + params
    req = urllib.request.Request(init_url, headers={"User-Agent": "Android-3.59.1"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        info = strip_prefix(resp.read().decode("utf-8"))

    if info.get("code") != 0 or not info.get("qr") or not info.get("lp"):
        print(json.dumps({"ok": False, "stage": "init", "code": info.get("code"), "desc": info.get("desc")}, ensure_ascii=False))
        return 1

    qr_url = str(info["qr"])
    lp_url = str(info["lp"])
    timeout_s = int(info.get("timeout") or 300)

    # 下载二维码 PNG 到本地静态页目录
    qr_req = urllib.request.Request(qr_url, headers={"User-Agent": "Android-3.59.1"})
    with urllib.request.urlopen(qr_req, timeout=15) as resp:
        qr_bytes = resp.read()
    (PAGES_DIR / "qr.png").write_bytes(qr_bytes)

    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>小米健康只读授权扫码</title>
<style>
  body {{ margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center;
         background:#0e1222; color:#eef2ff; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; }}
  .card {{ background:#171d35; border:1px solid #2b355e; border-radius:20px; padding:32px 40px;
           text-align:center; max-width:380px; box-shadow:0 20px 60px rgba(0,0,0,.45); }}
  h1 {{ font-size:20px; margin:0 0 8px; font-weight:600; }}
  p {{ font-size:13px; color:#a9b4d8; margin:0 0 20px; line-height:1.6; }}
  .qr-wrap {{ background:#fff; padding:16px; border-radius:16px; display:inline-block; }}
  img {{ display:block; width:260px; height:260px; }}
  .meta {{ margin-top:16px; font-size:12px; color:#8b97be; }}
</style>
</head>
<body>
  <div class="card">
    <h1>小米健康云只读授权</h1>
    <p>打开小米手机「设置 → 小米账号」右上角扫一扫。<br>扫码确认后凭据将直接以 0600 权限落本地，不经过聊天记录。</p>
    <div class="qr-wrap"><img src="qr.png?t={int(datetime.now().timestamp())}" alt="Xiaomi QR"></div>
    <div class="meta">有效期约 {timeout_s} 秒 · sid=miothealth · 只读体征同步</div>
  </div>
</body>
</html>
"""
    (PAGES_DIR / "index.html").write_text(html, encoding="utf-8")
    (PAGES_DIR / "ready.flag").write_text("ready\n", encoding="utf-8")

    # 长轮询等待扫码确认（最多 300 秒）
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    lp_req = urllib.request.Request(lp_url, headers={"User-Agent": "Android-3.59.1"})
    try:
        with opener.open(lp_req, timeout=timeout_s + 15) as resp:
            lp_raw = resp.read().decode("utf-8")
    except Exception as exc:
        print(json.dumps({"ok": False, "stage": "long_polling", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2

    lp_info = strip_prefix(lp_raw)
    if lp_info.get("code") != 0 or not lp_info.get("ssecurity") or not lp_info.get("location"):
        print(json.dumps({"ok": False, "stage": "lp_result", "code": lp_info.get("code"), "desc": lp_info.get("desc")}, ensure_ascii=False))
        return 3

    ssecurity = str(lp_info["ssecurity"])
    user_id = str(lp_info.get("userId") or "")
    c_user_id = str(lp_info.get("cUserId") or "")
    pass_token = str(lp_info.get("passToken") or "")
    nonce = lp_info["nonce"]
    location = str(lp_info["location"])

    sign_raw = f"nonce={nonce}&{ssecurity}".encode("utf-8")
    client_sign = base64.b64encode(hashlib.sha1(sign_raw).digest()).decode("ascii")
    sep = "&" if "?" in location else "?"
    sts_url = f"{location}{sep}clientSign={urllib.parse.quote(client_sign)}"
    sts_req = urllib.request.Request(sts_url, headers={"User-Agent": "Android-3.59.1"})
    with opener.open(sts_req, timeout=15) as resp:
        _ = resp.read()

    service_token = ""
    for cookie in jar:
        if cookie.name == "serviceToken" and cookie.value and cookie.value != "miothealth":
            service_token = cookie.value
        elif cookie.name == "cUserId" and cookie.value and not c_user_id:
            c_user_id = cookie.value
        elif cookie.name == "passToken" and cookie.value and not pass_token:
            pass_token = cookie.value

    if not service_token:
        print(json.dumps({"ok": False, "stage": "sts", "error": "missing serviceToken"}, ensure_ascii=False))
        return 4

    creds = {
        "userId": user_id,
        "cUserId": c_user_id or user_id,
        "passToken": pass_token,
        "serviceToken": service_token,
        "ssecurity": ssecurity,
        "sid": "miothealth",
        "deviceId": secrets.token_hex(8).upper(),
        "updatedAt": datetime.now(CST).isoformat(timespec="seconds"),
    }
    save_0600(PLUGIN_CRED_PATH, creds)
    save_0600(SPIKE_CRED_PATH, creds)

    # 清理临时二维码文件
    for fn in ("qr.png", "index.html", "ready.flag"):
        p = PAGES_DIR / fn
        if p.exists():
            p.unlink()

    # 立即执行 SG-2 脱敏真云端探测
    probe_proc = subprocess.run(
        [sys.executable, str(PROBE_SCRIPT), "--probe", "--hours", "24", "--out", str(REPORT_PATH)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    print(
        json.dumps(
            {
                "ok": True,
                "cUserId_masked": mask(creds["cUserId"]),
                "has_passToken": bool(pass_token),
                "plugin_cred_mode": oct(os.stat(PLUGIN_CRED_PATH).st_mode & 0o777),
                "probe_exit_code": probe_proc.returncode,
                "probe_stdout": probe_proc.stdout.strip()[:1200],
                "probe_stderr": probe_proc.stderr.strip()[:400],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
