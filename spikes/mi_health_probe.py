#!/usr/bin/env python3
"""SG-2 探针：验证小米健康云 (hlth.io.mi.com / sid=miothealth) 数据粒度与上云延迟。

遵守 SEC-001：
- 凭据仅以 0600 权限保存在 git-ignored 的 spikes/local/mi_credentials.json；
- 终端输出全程脱敏，不打印 passToken、serviceToken、ssecurity 或完整 userId。
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import getpass
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import statistics
import struct
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

TZ_CN = timezone(timedelta(hours=8))
HLTH_BASE = "https://hlth.io.mi.com"
PASSPORT_LOGIN_URL = "https://account.xiaomi.com/pass/serviceLogin?sid=miothealth&_json=true"
PASSPORT_AUTH2_URL = "https://account.xiaomi.com/pass/serviceLoginAuth2"
LOCAL_DIR = Path(__file__).resolve().parent / "local"
CREDS_PATH = LOCAL_DIR / "mi_credentials.json"


def _mask(text: str) -> str:
    if len(text) <= 4:
        return "***"
    return f"{text[:2]}***{text[-2:]}"


class RC4Drop1024:
    """Xiaomi 应用层流密码：初始化 RC4 后丢弃前 1024 字节密钥流。"""

    def __init__(self, key: bytes) -> None:
        s = list(range(256))
        j = 0
        klen = len(key)
        for i in range(256):
            j = (j + s[i] + key[i % klen]) & 0xFF
            s[i], s[j] = s[j], s[i]
        self._s = s
        self._i = 0
        self._j = 0
        _ = self.crypt(bytes(1024))

    def crypt(self, payload: bytes) -> bytes:
        s = self._s
        i, j = self._i, self._j
        out = bytearray(len(payload))
        for idx, byte in enumerate(payload):
            i = (i + 1) & 0xFF
            j = (j + s[i]) & 0xFF
            s[i], s[j] = s[j], s[i]
            out[idx] = byte ^ s[(s[i] + s[j]) & 0xFF]
        self._i, self._j = i, j
        return bytes(out)


def _strip_xiaomi_prefix(raw: str) -> dict[str, Any]:
    prefix = "&&&START&&&"
    body = raw[len(prefix):] if raw.startswith(prefix) else raw
    parsed = json.loads(body)
    if not isinstance(parsed, dict):
        raise RuntimeError("小米通行证响应不是 JSON 对象")
    return parsed


def _save_creds_0600(data: dict[str, Any]) -> None:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = CREDS_PATH.with_suffix(".json.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        os.chmod(tmp_path, 0o600)
        json.dump(data, handle, indent=2, ensure_ascii=False)
    os.replace(tmp_path, CREDS_PATH)
    os.chmod(CREDS_PATH, 0o600)


def _load_creds() -> dict[str, Any]:
    if not CREDS_PATH.exists():
        raise FileNotFoundError(f"未找到本地凭据文件：{CREDS_PATH}，请先使用 --import-pass-token 或 --login-password")
    return json.loads(CREDS_PATH.read_text(encoding="utf-8"))


def _complete_sts(
    opener: urllib.request.OpenerDirector,
    jar: http.cookiejar.CookieJar,
    info: dict[str, Any],
    fallback_pass_token: str = "",
) -> dict[str, Any]:
    ssecurity = str(info["ssecurity"])
    user_id = str(info["userId"])
    c_user_id = str(info.get("cUserId") or "")
    pass_token = str(info.get("passToken") or fallback_pass_token)
    nonce = info["nonce"]
    location = str(info["location"])

    sign_raw = f"nonce={nonce}&{ssecurity}".encode("utf-8")
    client_sign = base64.b64encode(hashlib.sha1(sign_raw).digest()).decode("ascii")
    sep = "&" if "?" in location else "?"
    sts_url = f"{location}{sep}clientSign={urllib.parse.quote(client_sign)}"

    req = urllib.request.Request(sts_url, headers={"User-Agent": "Android-3.59.1"})
    with opener.open(req, timeout=15):
        pass

    service_token = ""
    for cookie in jar:
        if cookie.name == "serviceToken" and cookie.value and cookie.value != "miothealth":
            service_token = cookie.value
        elif cookie.name == "cUserId" and cookie.value and not c_user_id:
            c_user_id = cookie.value
        elif cookie.name == "passToken" and cookie.value and not pass_token:
            pass_token = cookie.value

    if not service_token:
        raise RuntimeError("STS 回调未下发有效 serviceToken")

    creds = {
        "userId": user_id,
        "cUserId": c_user_id or user_id,
        "passToken": pass_token,
        "serviceToken": service_token,
        "ssecurity": ssecurity,
        "sid": "miothealth",
        "deviceId": str(info.get("_deviceId") or secrets.token_hex(8).upper()),
        "updatedAt": datetime.now(TZ_CN).isoformat(timespec="seconds"),
    }
    _save_creds_0600(creds)
    return creds


def refresh_via_pass_token(user_id: str, pass_token: str, device_id: str | None = None) -> dict[str, Any]:
    """用 userId + passToken 免密换取/续期 miothealth 会话。"""
    dev_id = device_id or secrets.token_hex(8).upper()
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    cookie_header = (
        f"userId={user_id}; passToken={pass_token}; "
        f"deviceId={dev_id}; sdkVersion=accountsdk-18.8.15"
    )
    headers = {
        "User-Agent": f"Dalvik/2.1.0 (Linux; U; Android 14) APP/com.xiaomi.mihome APPV/10.5.201",
        "Cookie": cookie_header,
    }
    req = urllib.request.Request(PASSPORT_LOGIN_URL, headers=headers)
    with opener.open(req, timeout=15) as resp:
        info = _strip_xiaomi_prefix(resp.read().decode("utf-8"))

    if info.get("code") != 0 or not info.get("location") or not info.get("ssecurity"):
        raise RuntimeError(f"passToken 换取会话失败（code={info.get('code')}, desc={info.get('desc')}）")
    info["_deviceId"] = dev_id
    return _complete_sts(opener, jar, info, fallback_pass_token=pass_token)


def interactive_import_pass_token() -> dict[str, Any]:
    print("=== 导入小米账号 passToken（推荐：避开命令行二次验证风控）===")
    print("获取方式：浏览器打开并登录 https://account.xiaomi.com ，按 F12 → Application → Cookies")
    print("复制 account.xiaomi.com 下的 userId 与 passToken（输入 passToken 时终端不回显）。")
    user_id = input("请输入 userId: ").strip()
    pass_token = getpass.getpass("请输入 passToken (不回显): ").strip()
    if not user_id or not pass_token:
        raise ValueError("userId 与 passToken 不能为空")
    creds = refresh_via_pass_token(user_id, pass_token)
    print(f"[+] 会话换取成功（账号 {_mask(user_id)}），已以 0600 权限写入 {CREDS_PATH}")
    return creds


def interactive_password_login() -> dict[str, Any]:
    print("=== 小米账号密码登录 (sid=miothealth) ===")
    user = input("请输入小米账号 (手机号/邮箱/小米ID): ").strip()
    pwd = getpass.getpass("请输入密码 (不回显、不落盘): ")
    dev_id = secrets.token_hex(8).upper()
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    headers = {
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 14) APP/com.xiaomi.mihome APPV/10.5.201",
        "Cookie": f"deviceId={dev_id}; sdkVersion=accountsdk-18.8.15",
    }
    with opener.open(urllib.request.Request(PASSPORT_LOGIN_URL, headers=headers), timeout=15) as r1:
        info1 = _strip_xiaomi_prefix(r1.read().decode("utf-8"))

    pwd_md5 = hashlib.md5(pwd.encode("utf-8")).hexdigest().upper()
    form = {
        "_json": "true",
        "qs": info1.get("qs", "%3Fsid%3Dmiothealth%26_json%3Dtrue"),
        "sid": "miothealth",
        "_sign": info1.get("_sign", ""),
        "callback": info1.get("callback", "https://hlth.io.mi.com/sts"),
        "user": user,
        "hash": pwd_md5,
    }
    req2 = urllib.request.Request(
        PASSPORT_AUTH2_URL,
        data=urllib.parse.urlencode(form).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with opener.open(req2, timeout=15) as r2:
        info2 = _strip_xiaomi_prefix(r2.read().decode("utf-8"))

    if info2.get("notificationUrl"):
        raise RuntimeError(
            "触发小米异地/新设备二次安全验证（2FA）。建议改用浏览器登录 https://account.xiaomi.com "
            "后运行 `python3 spikes/mi_health_probe.py --import-pass-token` 直接导入 passToken。"
        )
    if info2.get("code") != 0 or not info2.get("location"):
        raise RuntimeError(f"密码登录未通过（code={info2.get('code')}, desc={info2.get('desc')}）")

    info2["_deviceId"] = dev_id
    creds = _complete_sts(opener, jar, info2)
    print(f"[+] 登录成功（账号 {_mask(str(creds['userId']))}），已以 0600 权限写入 {CREDS_PATH}")
    return creds


class MiHealthProbeClient:
    def __init__(self, creds: dict[str, Any]) -> None:
        self._creds = creds

    @staticmethod
    def gen_nonce(now_ts: float | None = None) -> str:
        ts = time.time() if now_ts is None else now_ts
        return base64.b64encode(os.urandom(8) + struct.pack(">i", int(ts // 60))).decode("ascii")

    @staticmethod
    def signed_nonce(ssecurity: str, nonce: str) -> str:
        digest = hashlib.sha256(base64.b64decode(ssecurity) + base64.b64decode(nonce)).digest()
        return base64.b64encode(digest).decode("ascii")

    @staticmethod
    def sha1_sig(method: str, uri_path: str, params: dict[str, str], snonce: str) -> str:
        parts = [method.upper(), uri_path]
        for key in sorted(params):
            parts.append(f"{key}={params[key]}")
        parts.append(snonce)
        return base64.b64encode(hashlib.sha1("&".join(parts).encode("utf-8")).digest()).decode("ascii")

    def post(self, uri_path: str, payload: dict[str, Any], *, allow_refresh: bool = True) -> dict[str, Any]:
        ssecurity = str(self._creds["ssecurity"])
        nonce = self.gen_nonce()
        snonce = self.signed_nonce(ssecurity, nonce)
        snonce_bytes = base64.b64decode(snonce)

        plain_params = {"data": json.dumps(payload, separators=(",", ":"))}
        plain_params["rc4_hash__"] = self.sha1_sig("POST", uri_path, plain_params, snonce)

        cipher = RC4Drop1024(snonce_bytes)
        enc_params: dict[str, str] = {}
        for key in sorted(plain_params):
            enc_params[key] = base64.b64encode(cipher.crypt(plain_params[key].encode("utf-8"))).decode("ascii")
        enc_params["signature"] = self.sha1_sig("POST", uri_path, enc_params, snonce)
        enc_params["_nonce"] = nonce

        req = urllib.request.Request(
            HLTH_BASE + uri_path,
            data=urllib.parse.urlencode(enc_params).encode("utf-8"),
            method="POST",
        )
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        req.add_header("X-XIAOMI-PROTOCAL-FLAG-CLI", "PROTOCAL-HTTP2")
        req.add_header("User-Agent", "Android-3.59.1")
        req.add_header(
            "Cookie",
            f"cUserId={self._creds['cUserId']}; serviceToken={self._creds['serviceToken']}; locale=zh_CN",
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw_text = resp.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            if err.code == 401 and allow_refresh and self._creds.get("passToken"):
                self._creds = refresh_via_pass_token(
                    str(self._creds["userId"]),
                    str(self._creds["passToken"]),
                    str(self._creds.get("deviceId") or ""),
                )
                return self.post(uri_path, payload, allow_refresh=False)
            raise RuntimeError(f"小米健康云 HTTP {err.code}") from err

        decrypted = RC4Drop1024(snonce_bytes).crypt(base64.b64decode(raw_text)).decode("utf-8")
        body = json.loads(decrypted)
        if body.get("code") != 0:
            raise RuntimeError(f"小米健康云业务错误 code={body.get('code')} message={body.get('message')}")
        result = body.get("result")
        return result if isinstance(result, dict) else {}

    def fetch_by_time(self, key: str, start_ts: int, end_ts: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        next_key = ""
        while True:
            payload: dict[str, Any] = {"start_time": start_ts, "end_time": end_ts, "key": key}
            if next_key:
                payload["next_key"] = next_key
            res = self.post("/app/v1/data/get_fitness_data_by_time", payload)
            batch = res.get("data_list")
            if isinstance(batch, list):
                out.extend(x for x in batch if isinstance(x, dict))
            if not res.get("has_more") or not res.get("next_key"):
                break
            next_key = str(res["next_key"])
        return out

    def fetch_daily_sleep(self, start_ts: int, end_ts: int) -> list[dict[str, Any]]:
        res = self.post(
            "/app/v1/data/get_aggregated_fitness_data_by_time",
            {
                "tag": "daily_report",
                "key": "sleep",
                "start_time": start_ts,
                "end_time": end_ts,
                "reverse": True,
                "limit": 14,
            },
        )
        batch = res.get("data_list")
        return [x for x in batch if isinstance(x, dict)] if isinstance(batch, list) else []


def _redact_schema(obj: Any, depth: int = 0) -> Any:
    """提取脱敏后的样本结构与字段类型，不泄露任何账号或设备标识。"""
    if depth >= 3:
        return type(obj).__name__
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in sorted(obj.items()):
            low = str(k).lower()
            if any(tok in low for tok in ("id", "token", "did", "mac", "uid", "sn")):
                out[k] = f"<redacted:{type(v).__name__}>"
            else:
                out[k] = _redact_schema(v, depth + 1)
        return out
    if isinstance(obj, list):
        if not obj:
            return []
        return {"list_len": len(obj), "item_sample": _redact_schema(obj[0], depth + 1)}
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, (int, float)):
        return obj
    if isinstance(obj, str):
        return f"<str len={len(obj)}>"
    return type(obj).__name__


def _summarize_key(name: str, items: list[dict[str, Any]], now_ts: int) -> dict[str, Any]:
    if not items:
        return {"key": name, "count": 0, "status": "empty"}
    def _item_ts(item: dict[str, Any]) -> int | None:
        for field in ("time", "update_time", "timestamp"):
            val = item.get(field)
            if isinstance(val, (int, float)) and val > 0:
                return int(val)
        return None

    sorted_items = sorted(items, key=lambda x: _item_ts(x) or 0)
    times = [ts for x in sorted_items if (ts := _item_ts(x)) is not None]
    sids = sorted({_mask(str(x.get("sid", "default"))) for x in sorted_items})
    latest_item = sorted_items[-1]
    gaps = [b - a for a, b in zip(times, times[1:]) if b > a]
    sample_val_raw = latest_item.get("value")
    val_keys: list[str] = []
    sample_schema: Any = None
    if isinstance(sample_val_raw, str):
        try:
            parsed = json.loads(sample_val_raw)
            if isinstance(parsed, dict):
                val_keys = sorted(parsed.keys())
            sample_schema = _redact_schema(parsed)
        except ValueError:
            val_keys = ["<non-json-string>"]
            sample_schema = f"<str len={len(sample_val_raw)}>"
    elif isinstance(sample_val_raw, dict):
        val_keys = sorted(sample_val_raw.keys())
        sample_schema = _redact_schema(sample_val_raw)
    else:
        sample_schema = _redact_schema(sample_val_raw)

    return {
        "key": name,
        "count": len(items),
        "item_keys": sorted(latest_item.keys()),
        "sources_masked": sids,
        "earliest_at": datetime.fromtimestamp(times[0], TZ_CN).isoformat(timespec="seconds") if times else None,
        "latest_at": datetime.fromtimestamp(times[-1], TZ_CN).isoformat(timespec="seconds") if times else None,
        "lag_minutes": round((now_ts - times[-1]) / 60.0, 1) if times else None,
        "gap_seconds_min_med_max": (
            [min(gaps), int(statistics.median(gaps)), max(gaps)] if gaps else None
        ),
        "value_fields": val_keys,
        "latest_value_schema": sample_schema,
    }


def _safe_probe(name: str, fn: Any, now_ts: int) -> dict[str, Any]:
    try:
        return _summarize_key(name, fn(), now_ts)
    except Exception as exc:
        return {"key": name, "status": "error", "error": f"{type(exc).__name__}: {exc}"}


def _save_report_0600(report: dict[str, Any]) -> Path:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    report_path = LOCAL_DIR / "mi_health_probe_report.json"
    tmp_path = report_path.with_suffix(".json.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        os.chmod(tmp_path, 0o600)
        json.dump(report, handle, indent=2, ensure_ascii=False)
    os.replace(tmp_path, report_path)
    os.chmod(report_path, 0o600)
    return report_path


def run_self_test() -> None:
    """离线校验 RC4-Drop1024 与签名管线可逆且确定。"""
    ssec = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
    nonce = MiHealthProbeClient.gen_nonce(1_796_640_000)
    snonce = MiHealthProbeClient.signed_nonce(ssec, nonce)
    raw = b'{"key":"steps","start_time":1,"end_time":2}'
    enc = RC4Drop1024(base64.b64decode(snonce)).crypt(raw)
    dec = RC4Drop1024(base64.b64decode(snonce)).crypt(enc)
    assert dec == raw and enc != raw
    sig = MiHealthProbeClient.sha1_sig("POST", "/app/v1/data/get_fitness_data_by_time", {"data": "{}"}, snonce)
    assert len(base64.b64decode(sig)) == 20
    print("[OK] SG-2 离线加密与签名管线自检通过")


def main() -> None:
    parser = argparse.ArgumentParser(description="SG-2 小米健康云粒度与上云延迟探针")
    parser.add_argument("--self-test", action="store_true", help="运行离线加密签名自检")
    parser.add_argument("--import-pass-token", action="store_true", help="交互式导入浏览器 userId + passToken")
    parser.add_argument("--login-password", action="store_true", help="交互式账号密码登录")
    parser.add_argument("--hours", type=int, default=48, help="回溯探查小时数（默认 48）")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return
    if args.import_pass_token:
        creds = interactive_import_pass_token()
    elif args.login_password:
        creds = interactive_password_login()
    else:
        creds = _load_creds()

    client = MiHealthProbeClient(creds)
    now_ts = int(time.time())
    start_ts = now_ts - args.hours * 3600

    report = {
        "probed_at": datetime.now(TZ_CN).isoformat(timespec="seconds"),
        "window_hours": args.hours,
        "metrics": [
            _safe_probe("steps", lambda: client.fetch_by_time("steps", start_ts, now_ts + 300), now_ts),
            _safe_probe("heart_rate", lambda: client.fetch_by_time("heart_rate", start_ts, now_ts + 300), now_ts),
            _safe_probe(
                "single_heart_rate",
                lambda: client.fetch_by_time("single_heart_rate", start_ts, now_ts + 300),
                now_ts,
            ),
            _safe_probe(
                "sleep_segments",
                lambda: client.fetch_by_time("sleep", start_ts - 86400 * 5, now_ts + 300),
                now_ts,
            ),
            _safe_probe(
                "sleep_daily_report",
                lambda: client.fetch_daily_sleep(start_ts - 86400 * 7, now_ts + 300),
                now_ts,
            ),
        ],
    }
    report_path = _save_report_0600(report)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"[+] 脱敏探查报告已以 0600 权限写入 {report_path}")


if __name__ == "__main__":
    main()
