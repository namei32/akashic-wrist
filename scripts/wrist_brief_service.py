"""Akashic Wrist v0.9.0 随身情报、真实体征聚合与中文神经网络语音简报服务。

设计原则：
1. 纯 Python 标准库（可直接在宿主 `/usr/bin/python3` 中零依赖运行）；
2. 对 `mi_health.sqlite3` 与 `wrist_pad_state.json` 严格只读（`mode=ro`），绝不抢锁或篡改核心状态；
3. 严守体征真实性铁律（HLT-001）：超过 45 分钟新鲜窗则如实标记 stale、返回 null，绝不编造数字；
4. 语音简报通过隔离的 `.tts-venv/bin/edge-tts` 异步合成并按内容 SHA-256 缓存为轻量 MP3（~30–60 KB）。
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from typing import Any

logger = logging.getLogger("wrist_brief_service")

CST = timezone(timedelta(hours=8))
DAILY_STEP_GOAL = 6000
STALE_AFTER_SECONDS = 45 * 60
STRETCH_ACK_WINDOW_SECONDS = 45 * 60
DEFAULT_TTS_VOICE = "zh-CN-XiaoyiNeural"
DEFAULT_TTS_RATE = "+4%"
DEFAULT_TTS_BIN = Path("/home/namei/akashic-wrist/.tts-venv/bin/edge-tts")
DEFAULT_TTS_CACHE_DIR = Path("/tmp/wrist_tts_cache")
DEFAULT_WATCH_DIR = Path("/home/namei/.akashic/workspace/watch")

REVIEW_SKIP_SOURCES = frozenset(
    {
        "phone.media",
        "phone.location",
        "phone.device",
        "wrist.feedback",
        "mi_health.posture",
        "mi_health.sleep",
        "mi_health.auth",
    }
)
REVIEW_VERDICT_LABELS = {
    "keep": ("留待看", "已记为好情报，值班员学到啦~"),
    "noise": ("太水(log)", "收到，以后同类少打扰你~"),
    "dig": ("深挖", "已标星深挖，稍后重点整理~"),
}


def now_cst() -> datetime:
    return datetime.now(CST)


def clip_text(text: str, limit: int) -> str:
    cleaned = " ".join(str(text or "").strip().split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)] + "…"


def verify_bearer_token(auth_header: str | None, expected_token: str) -> bool:
    if not auth_header or not expected_token:
        return False
    parts = auth_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    provided = parts[1].strip()
    if not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected_token.encode("utf-8"))


def _format_sleep_label(sleep_min: int | None) -> str:
    if not isinstance(sleep_min, int) or sleep_min <= 0:
        return "--"
    h, m = divmod(sleep_min, 60)
    if h > 0 and m > 0:
        return f"{h}h{m:02d}m"
    if h > 0:
        return f"{h}h"
    return f"{m}m"


def _format_sleep_spoken(sleep_min: int | None) -> str:
    if not isinstance(sleep_min, int) or sleep_min <= 0:
        return ""
    h, m = divmod(sleep_min, 60)
    if h > 0 and m > 0:
        return f"{h}小时{m}分钟"
    if h > 0:
        return f"{h}小时"
    return f"{m}分钟"


def _load_json_readonly(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".wrist_brief.", suffix=".tmp", dir=str(path.parent))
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


def read_mi_health_vitals(db_path: Path, *, now_ts: int | None = None) -> dict[str, Any]:
    """严格只读查询 mi_health.sqlite3 最新体征，遵守 45 分钟新鲜窗铁律。"""
    cur = int(time.time()) if now_ts is None else int(now_ts)
    empty = {
        "status": "unavailable",
        "hr_bpm": None,
        "steps": None,
        "step_goal": DAILY_STEP_GOAL,
        "sit_minutes": None,
        "vitality_pct": None,
        "sleep_min": None,
        "sleep_label": "--",
        "observed_hm": "--",
        "age_seconds": None,
    }
    if not db_path.exists():
        return empty

    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        conn.row_factory = sqlite3.Row
    except Exception as exc:
        logger.warning("wrist_brief.mi_health_open_failed path=%s err=%s", db_path, exc)
        return empty

    def _latest(metric_type: str) -> sqlite3.Row | None:
        return conn.execute(
            "SELECT ts, value_json, observed_at FROM samples WHERE metric_type = ? ORDER BY ts DESC LIMIT 1",
            (metric_type,),
        ).fetchone()

    def _extract_int(row: sqlite3.Row | None, key: str) -> int | None:
        if row is None:
            return None
        try:
            data = json.loads(row["value_json"])
            val = data.get(key) if isinstance(data, dict) else None
            return int(val) if isinstance(val, (int, float)) else None
        except Exception:
            return None

    try:
        hr_row = _latest("heart_rate")
        step_row = _latest("steps_daily")
        sit_row = _latest("posture")
        vit_row = _latest("vitality")
        sleep_row = _latest("sleep_daily")
    except Exception as exc:
        logger.warning("wrist_brief.mi_health_query_failed err=%s", exc)
        return empty
    finally:
        conn.close()

    sleep_min = _extract_int(sleep_row, "sleep_min")
    primary_ts = max(int(r["ts"]) if r is not None else 0 for r in (hr_row, step_row, sit_row, vit_row))
    if primary_ts <= 0:
        out = dict(empty)
        out["sleep_min"] = sleep_min
        out["sleep_label"] = _format_sleep_label(sleep_min)
        return out

    age_seconds = max(0, cur - primary_ts)
    status = "fresh" if age_seconds <= STALE_AFTER_SECONDS else "stale"
    obs_hm = datetime.fromtimestamp(primary_ts, tz=CST).strftime("%H:%M")

    steps_val = _extract_int(step_row, "steps")
    vit_val = _extract_int(vit_row, "vitality_pct")
    if vit_val is None and steps_val is not None:
        vit_val = max(5, min(100, int(round(steps_val / DAILY_STEP_GOAL * 100))))

    return {
        "status": status,
        "hr_bpm": _extract_int(hr_row, "bpm") if status == "fresh" else None,
        "steps": steps_val if status == "fresh" else None,
        "step_goal": DAILY_STEP_GOAL,
        "sit_minutes": _extract_int(sit_row, "sit_minutes") if status == "fresh" else None,
        "vitality_pct": vit_val if status == "fresh" else None,
        "sleep_min": sleep_min,
        "sleep_label": _format_sleep_label(sleep_min),
        "observed_hm": obs_hm,
        "age_seconds": age_seconds,
    }


def build_brief_payload(
    *,
    mi_health_db: Path,
    pad_state_path: Path,
    actions_path: Path,
    now: datetime | None = None,
) -> dict[str, Any]:
    """构建 GET /brief 精简实时体征 + 随身情报卡片 + 中文口播文本（严格 < 2 KiB）。"""
    cur = now or now_cst()
    now_ts = int(cur.timestamp())

    vitals = read_mi_health_vitals(mi_health_db, now_ts=now_ts)
    pad_state = _load_json_readonly(pad_state_path)
    actions_state = _load_json_readonly(actions_path)

    last_ack_ts = int(actions_state.get("last_stretch_ack_ts") or 0)
    recently_acked = last_ack_ts > 0 and (now_ts - last_ack_ts) < STRETCH_ACK_WINDOW_SECONDS
    last_ack_hm = datetime.fromtimestamp(last_ack_ts, tz=CST).strftime("%H:%M") if last_ack_ts > 0 else ""

    hr = vitals["hr_bpm"]
    steps = vitals["steps"]
    sit = vitals["sit_minutes"]
    vit = vitals["vitality_pct"]
    sleep_min = vitals["sleep_min"]
    sleep_label = vitals["sleep_label"]

    # 1. 体态状态判定
    if recently_acked:
        posture_level = "acked"
        posture_line = f"{last_ack_hm} 刚起身活动过，状态很棒~"
    elif vitals["status"] != "fresh" or sit is None:
        posture_level = "unknown"
        posture_line = "等待小米健康同步最新体征"
    elif sit >= 75:
        posture_level = "alert"
        posture_line = f"已连坐 {sit} 分钟，快起来走两步吧"
    elif sit >= 45:
        posture_level = "warn"
        posture_line = f"连坐 {sit} 分钟啦，起身倒杯水伸懒腰"
    else:
        posture_level = "ok"
        posture_line = f"连坐 {sit} 分钟，体态很轻松呀"

    vitals["posture_level"] = posture_level
    vitals["posture_line"] = posture_line

    # 2. 动态组装 2~3 张真实随身卡片（零造假数据）
    cards: list[dict[str, str]] = []
    if vitals["status"] == "fresh":
        hr_str = f"心率 {hr}" if hr is not None else "心率 --"
        sit_str = f"连坐 {sit} 分" if sit is not None else "久坐 --"
        cards.append(
            {
                "id": "card_posture",
                "tag": "体征",
                "tone": "warn" if posture_level in ("warn", "alert") else "ok",
                "title": clip_text(f"{hr_str} · {sit_str}", 18),
                "detail": clip_text(posture_line, 24),
            }
        )
        rem_steps = max(0, DAILY_STEP_GOAL - int(steps or 0))
        step_title = f"{steps} 步 · 睡了 {sleep_label}" if steps is not None else f"昨晚睡了 {sleep_label}"
        step_detail = (
            f"今日已达标 ({vit or 100}%)，好棒!"
            if (steps is not None and rem_steps == 0)
            else (f"完成 {vit or 0}%，再走 {rem_steps} 步达标" if steps is not None else "抬腕同步后更新今日步数")
        )
        cards.append(
            {
                "id": "card_vitality",
                "tag": "活力",
                "tone": "ok" if (steps is not None and rem_steps == 0) else "info",
                "title": clip_text(step_title, 18),
                "detail": clip_text(step_detail, 24),
            }
        )
    else:
        cards.append(
            {
                "id": "card_sync",
                "tag": "体征",
                "tone": "info",
                "title": f"上次同步 {vitals['observed_hm']}",
                "detail": f"昨晚睡眠 {sleep_label} · 等待最新心跳",
            }
        )

    # 若主屏存在有效情感轻语或待拍板提议，也同步进第 3 张速览卡
    raw_prop = pad_state.get("active_proposal")
    raw_expr = pad_state.get("expression")
    if isinstance(raw_prop, dict) and raw_prop.get("status") == "pending" and float(raw_prop.get("expires_ts") or 0) > now_ts:
        cards.append(
            {
                "id": "card_proposal",
                "tag": "拍板",
                "tone": "warn",
                "title": clip_text(str(raw_prop.get("title") or "有新提议等你点头"), 18),
                "detail": "左滑回主屏即可一键确认",
            }
        )
    elif isinstance(raw_expr, dict) and float(raw_expr.get("expires_ts") or 0) > now_ts and str(raw_expr.get("text") or "").strip():
        cards.append(
            {
                "id": "card_expr",
                "tag": "轻语",
                "tone": "info",
                "title": clip_text(str(raw_expr.get("text")), 18),
                "detail": "来自啾啾的当前观察",
            }
        )

    # 3. 合成自然口语中文播报文本（用于 @system.audio 播放）
    spoken_parts: list[str] = []
    if vitals["status"] == "fresh":
        if hr is not None:
            spoken_parts.append(f"现在心率{hr}")
        if steps is not None:
            spoken_parts.append(f"今天走了{steps}步")
        if recently_acked:
            spoken_parts.append("你刚刚已经起身活动过，状态很棒")
        elif sit is not None and sit >= 45:
            spoken_parts.append(f"已经连坐{sit}分钟啦，记得起来倒杯水伸个懒腰")
        elif sit is not None:
            spoken_parts.append(f"连坐{sit}分钟，状态很轻松")
    else:
        spoken_parts.append("刚刚还没有拉到最新的实时心率")

    sleep_spoken = _format_sleep_spoken(sleep_min)
    if sleep_spoken:
        spoken_parts.append(f"昨晚睡了{sleep_spoken}")

    if isinstance(raw_prop, dict) and raw_prop.get("status") == "pending" and float(raw_prop.get("expires_ts") or 0) > now_ts:
        spoken_parts.append(f"主屏还有一条提议等你拍板，{clip_text(str(raw_prop.get('title') or ''), 16)}")

    speech_text = "，".join(spoken_parts) + "。"
    audio_hash = hashlib.sha256(speech_text.encode("utf-8")).hexdigest()[:12]

    return {
        "schema_version": 1,
        "server_ts": now_ts,
        "vitals": vitals,
        "cards": cards[:3],
        "speech_text": speech_text,
        "audio_hash": audio_hash,
        "last_stretch_ack_hm": last_ack_hm,
    }


def _resolve_tts_proxy(wrist_config_path: Path | None = None) -> str | None:
    for env_key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return val
    if wrist_config_path and wrist_config_path.exists():
        cfg = _load_json_readonly(wrist_config_path)
        p = str(cfg.get("tts_proxy") or "").strip()
        if p:
            return p
    return None


async def synthesize_brief_mp3(
    speech_text: str,
    audio_hash: str,
    *,
    cache_dir: Path = DEFAULT_TTS_CACHE_DIR,
    tts_bin: Path = DEFAULT_TTS_BIN,
    voice: str = DEFAULT_TTS_VOICE,
    rate: str = DEFAULT_TTS_RATE,
    wrist_config_path: Path | None = None,
) -> Path:
    """按内容哈希缓存生成中文神经网络语音 MP3。"""
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"brief_{audio_hash}.mp3"
    if target.exists() and target.stat().st_size > 1024:
        return target

    if not tts_bin.exists():
        raise RuntimeError(f"TTS binary missing: {tts_bin}")

    tmp_path = cache_dir / f".brief_{audio_hash}_{os.getpid()}_{int(time.time() * 1000)}.mp3"
    cmd = [
        str(tts_bin),
        "--voice",
        voice,
        f"--rate={rate}",
        "--text",
        speech_text,
        "--write-media",
        str(tmp_path),
    ]
    proxy = _resolve_tts_proxy(wrist_config_path)
    if proxy:
        cmd.extend(["--proxy", proxy])

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=15.0)
        if proc.returncode != 0 or not tmp_path.exists() or tmp_path.stat().st_size < 1024:
            err_msg = stderr.decode("utf-8", errors="replace").strip()[-240:]
            raise RuntimeError(f"edge-tts failed rc={proc.returncode}: {err_msg}")
        os.replace(tmp_path, target)
        # Keep cache tidy (retain latest 16 MP3 files)
        mp3s = sorted(cache_dir.glob("brief_*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in mp3s[16:]:
            old.unlink(missing_ok=True)
        return target
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _encode_header_utf8(value: str) -> str:
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        return ""
    if all(32 <= ord(ch) <= 126 for ch in cleaned):
        return cleaned
    b64 = base64.b64encode(cleaned.encode("utf-8")).decode("ascii")
    return f"=?UTF-8?B?{b64}?="


async def _send_ntfy_summary(ntfy_cfg_path: Path, title: str, message: str) -> tuple[str, str]:
    cfg = _load_json_readonly(ntfy_cfg_path)
    if not cfg or not cfg.get("enabled"):
        return "disabled", "ntfy_not_enabled"
    sock = str(cfg.get("socket_path") or "").strip()
    topic = str(cfg.get("topic") or "").strip().lstrip("/")
    token = str(cfg.get("token") or "").strip()
    if not sock or not topic or not token or not Path(sock).exists():
        return "failed", "ntfy_unavailable"
    body = message.strip().encode("utf-8")
    req = (
        f"POST /{topic} HTTP/1.1\r\n"
        "Host: localhost\r\n"
        f"Authorization: Bearer {token}\r\n"
        f"X-Title: {_encode_header_utf8(title)}\r\n"
        "X-Priority: 3\r\n"
        "X-Cache: yes\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii") + body
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_unix_connection(sock), timeout=2.0)
        try:
            writer.write(req)
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), timeout=2.0)
            parts = line.decode("ascii", errors="replace").split()
            code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
            return ("sent", f"http_{code}") if 200 <= code < 300 else ("failed", f"http_{code}")
        finally:
            writer.close()
            await writer.wait_closed()
    except Exception as exc:
        return "failed", f"error:{type(exc).__name__}"


async def handle_brief_action(
    action_id: str,
    *,
    mi_health_db: Path,
    pad_state_path: Path,
    actions_path: Path,
    ntfy_cfg_path: Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """处理第 3 屏 AI 指令台的腕上即时动作。"""
    cur = now or now_cst()
    now_ts = int(cur.timestamp())
    act = str(action_id or "").strip()

    if act == "stretch_ack":
        def _save_stretch() -> None:
            state = _load_json_readonly(actions_path)
            state["last_stretch_ack_ts"] = now_ts
            state["stretch_ack_count"] = int(state.get("stretch_ack_count") or 0) + 1
            _atomic_write_json(actions_path, state)

        await asyncio.to_thread(_save_stretch)
        return {
            "ok": True,
            "action": act,
            "ack_line": "太棒啦，起身舒展一下真乖~",
            "last_stretch_ack_hm": cur.strftime("%H:%M"),
        }

    if act == "push_vitals_card":
        brief = await asyncio.to_thread(
            build_brief_payload,
            mi_health_db=mi_health_db,
            pad_state_path=pad_state_path,
            actions_path=actions_path,
            now=cur,
        )
        v = brief["vitals"]
        title = f"啾啾 · 体征速报 ({v['observed_hm']})"
        hr_t = f"心率{v['hr_bpm']}" if v["hr_bpm"] is not None else "心率--"
        st_t = f"{v['steps']}步" if v["steps"] is not None else "步数--"
        sit_t = f"连坐{v['sit_minutes']}分" if v["sit_minutes"] is not None else "久坐--"
        msg = f"{hr_t} · {st_t} · {sit_t} · 睡{v['sleep_label']}"
        if ntfy_cfg_path is None:
            return {"ok": False, "error": "ntfy_unconfigured", "ack_line": "通知通道未配置"}
        st, detail = await _send_ntfy_summary(ntfy_cfg_path, title, msg)
        if st == "sent":
            return {"ok": True, "action": act, "notify_status": st, "ack_line": "已把体征速报同步到手机啦~"}
        return {"ok": False, "action": act, "notify_status": st, "detail": detail, "ack_line": "同步失败，稍后再试哦"}

    return {"ok": False, "error": "unknown_action", "ack_line": "暂不支持这个指令"}


def _clean_md_line(text: str) -> str:
    cleaned = str(text or "").replace("**", "").replace("`", "").replace("\r", " ").replace("\n", " ")
    return " ".join(cleaned.strip().split())


def _clip_display(text: str, max_units: int, *, ellipsis: str = "…") -> str:
    """按中英文视觉宽度裁剪（中文=2 单位，ASCII=1 单位），尽量不在英文单词中间硬切。"""
    cleaned = " ".join(str(text or "").strip().split())
    if not cleaned:
        return ""
    units = 0
    cut_idx = len(cleaned)
    for idx, ch in enumerate(cleaned):
        w = 2 if ord(ch) > 127 else 1
        if units + w > max_units:
            cut_idx = idx
            break
        units += w
    if cut_idx >= len(cleaned):
        return cleaned
    head = cleaned[:cut_idx]
    # Avoid splitting an ASCII word in half if there's a nearby space
    if cut_idx < len(cleaned) and cleaned[cut_idx - 1 : cut_idx].isascii() and cleaned[cut_idx - 1 : cut_idx].isalnum():
        if cleaned[cut_idx].isascii() and cleaned[cut_idx].isalnum():
            sp = head.rfind(" ")
            if sp >= max(8, len(head) - 14):
                head = head[:sp]
    head = head.rstrip(" ，,。.;；:：-—|/｜（(")
    return (head + ellipsis) if ellipsis else head


def _split_text_title_summary(raw_text: str, src_label: str) -> tuple[str, str]:
    """当事件无独立 title 时，优雅拆分为标题与摘要，绝不腰斩英文单词。"""
    cleaned = _clean_md_line(raw_text)
    if not cleaned:
        return "", ""
    for sep in ("。", ". ", "｜", " | ", "；", "; ", " — ", " - "):
        if sep in cleaned:
            left, right = cleaned.split(sep, 1)
            left = left.strip()
            right = right.strip()
            if len(left) >= 8 and len(right) >= 6:
                return _clip_display(left, 44), _clip_display(right, 88)
    # Single headline without explicit summary separator
    if len(cleaned) <= 52:
        return _clip_display(cleaned, 48), f"来自 {src_label} 的最新动态，点击下方判例打分"
    title = _clip_display(cleaned, 44, ellipsis="")
    rest = cleaned[len(title) :].lstrip(" ，,。.;；:：-—|/")
    if not rest:
        return _clip_display(cleaned, 48), f"来自 {src_label} 的最新动态"
    return _clip_display(cleaned, 44), _clip_display(rest, 88)


def _parse_trail_status(trail_path: Path, now_ts: int) -> dict[str, Any]:
    """只读解析 watch/trail.md 尾部巡检心跳与连续失败数。"""
    out: dict[str, Any] = {
        "last_patrol_hm": "--",
        "last_patrol_kind": "等待巡检",
        "last_patrol_age_min": None,
        "recent_failures": 0,
    }
    if not trail_path.exists():
        return out
    try:
        lines = [ln.strip() for ln in trail_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip().startswith("- [")]
    except OSError:
        return out
    if not lines:
        return out

    # Count trailing failures from most recent entries
    recent_failures = 0
    for ln in reversed(lines[-8:]):
        if "（failure" in ln or "(failure" in ln:
            recent_failures += 1
        else:
            break
    out["recent_failures"] = recent_failures

    last = lines[-1]
    # Format: - [2026-12-15 14:29] 对话收尾｜...
    try:
        ts_end = last.index("]")
        ts_str = last[3:ts_end].strip()
        dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M").replace(tzinfo=CST)
        out["last_patrol_hm"] = dt.strftime("%H:%M")
        out["last_patrol_age_min"] = max(0, int((now_ts - dt.timestamp()) // 60))
        rest = last[ts_end + 1 :].strip()
        kind = rest.split("｜", 1)[0].split("|", 1)[0].strip()
        out["last_patrol_kind"] = clip_text(kind or "巡检完成", 10)
    except Exception:
        pass
    return out


def _read_active_note_alert(notes_path: Path) -> str:
    if not notes_path.exists():
        return ""
    try:
        for raw in notes_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("- "):
                body = line[2:].strip()
                if body.startswith("[") and "]" in body:
                    body = body.split("]", 1)[1].strip()
                cleaned = _clean_md_line(body)
                for sep in ("。", "；", "，需", "，下"):
                    if sep in cleaned:
                        first = cleaned.split(sep, 1)[0].strip()
                        if len(first) >= 10:
                            cleaned = first
                            break
                return _clip_display(cleaned, 52)
    except OSError:
        return ""
    return ""


def _load_reviewed_ids(reviews_path: Path, today_str: str) -> tuple[set[str], int]:
    reviewed: set[str] = set()
    today_count = 0
    if not reviews_path.exists():
        return reviewed, 0
    try:
        for raw in reviews_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line:
                continue
            obj = json.loads(line)
            if not isinstance(obj, dict):
                continue
            eid = str(obj.get("event_id") or "").strip()
            if eid:
                reviewed.add(eid)
            if str(obj.get("at") or "").startswith(today_str):
                today_count += 1
    except Exception:
        pass
    return reviewed, today_count


def _classify_source_tone(source: str) -> str:
    s = source.lower()
    if any(k in s for k in ("openai", "codex", "arxiv", "hugging", "akashic", "workspace", "github")):
        return "ai"
    if any(k in s for k in ("apex", "英雄联盟", "lol")):
        return "game"
    if any(k in s for k in ("job", "牛客", "boss", "求职")):
        return "job"
    return "life"


def _short_source_label(source: str) -> str:
    aliases = {
        "OpenAI 官方资讯（去重脚本）": "OpenAI 资讯",
        "OpenAI 官方资讯": "OpenAI 资讯",
        "Apex Legends 官方资讯": "Apex 资讯",
        "英雄联盟官方资讯": "LOL 官方",
        "Hugging Face 博客": "HF 博客",
        "牛客公开面经与工程讨论": "牛客工程",
        "arXiv AI 与 NLP": "arXiv AI",
        "ambient-today": "今日天气",
        "local-workspace": "本地工作区",
        "codex-releases": "Codex 发布",
        "phone.delivery": "外卖动态",
        "phone.shopping": "快递物流",
        "phone.job": "求职动态",
        "phone.wechat": "微信要事",
    }
    if source in aliases:
        return aliases[source]
    return clip_text(source, 10)


def _read_watch_events_and_queue(
    watch_dir: Path,
    reviewed_ids: set[str],
    cur: datetime,
    *,
    max_queue: int = 6,
) -> tuple[int, int, str, list[dict[str, str]]]:
    """统计今日事件总量与活跃源，并抽取最新待评判例卡片队列。"""
    events_dir = watch_dir / "events"
    today_str = cur.strftime("%Y-%m-%d")
    yest_str = (cur - timedelta(days=1)).strftime("%Y-%m-%d")

    today_total = 0
    today_sources: set[str] = set()
    last_event_hm = "--"
    candidates: list[dict[str, str]] = []
    seen_titles: set[str] = set()

    for idx, day_str in enumerate((today_str, yest_str)):
        fpath = events_dir / f"{day_str}.jsonl"
        if not fpath.exists():
            continue
        parsed: list[dict[str, Any]] = []
        try:
            for raw in fpath.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if isinstance(obj, dict):
                    parsed.append(obj)
        except Exception:
            continue

        if idx == 0:
            today_total = len(parsed)
            for item in parsed:
                src = str(item.get("source") or "").strip()
                if src:
                    today_sources.add(src)
            if parsed:
                at_last = str(parsed[-1].get("at") or "")
                if "T" in at_last and len(at_last) >= 16:
                    last_event_hm = at_last[11:16]

        for item in reversed(parsed):
            if len(candidates) >= max_queue:
                break
            eid = str(item.get("id") or "").strip()
            src = str(item.get("source") or "").strip()
            if not eid or not src or eid in reviewed_ids or src in REVIEW_SKIP_SOURCES:
                continue
            raw_title = _clean_md_line(str(item.get("title") or ""))
            raw_text = _clean_md_line(str(item.get("text") or ""))
            if "微信支付" in raw_title:
                continue
            src_label = _short_source_label(src)
            if raw_title:
                title = _clip_display(raw_title, 44)
                summary = _clip_display(raw_text or f"来自 {src_label} 的最新动态", 88)
            else:
                title, summary = _split_text_title_summary(raw_text, src_label)
            if not title or title in seen_titles:
                continue
            seen_titles.add(title)
            at_str = str(item.get("at") or "")
            hm = at_str[11:16] if "T" in at_str and len(at_str) >= 16 else day_str[5:]
            candidates.append(
                {
                    "id": eid[:24],
                    "source": src_label,
                    "raw_source": clip_text(src, 24),
                    "tone": _classify_source_tone(src),
                    "hm": hm,
                    "title": title,
                    "summary": summary,
                }
            )
        if len(candidates) >= max_queue:
            break

    return today_total, len(today_sources), last_event_hm, candidates


def build_sentinel_payload(
    *,
    watch_dir: Path,
    mi_health_db: Path,
    pad_state_path: Path,
    actions_path: Path,
    now: datetime | None = None,
) -> dict[str, Any]:
    """构建 GET /sentinel：值班哨兵心跳雷达 + 实时体征 + 腕上判例训练队列 + 语音战报。"""
    cur = now or now_cst()
    now_ts = int(cur.timestamp())
    today_str = cur.strftime("%Y-%m-%d")

    vitals = read_mi_health_vitals(mi_health_db, now_ts=now_ts)
    trail = _parse_trail_status(watch_dir / "trail.md", now_ts)
    note_alert = _read_active_note_alert(watch_dir / "notes.md")
    reviews_path = watch_dir / "wrist-reviews.jsonl"
    reviewed_ids, reviewed_today = _load_reviewed_ids(reviews_path, today_str)
    today_events, today_sources, last_event_hm, queue = _read_watch_events_and_queue(
        watch_dir, reviewed_ids, cur, max_queue=6
    )

    actions_state = _load_json_readonly(actions_path)
    last_ack_ts = int(actions_state.get("last_stretch_ack_ts") or 0)
    recently_acked = last_ack_ts > 0 and (now_ts - last_ack_ts) < STRETCH_ACK_WINDOW_SECONDS

    # 判定哨兵健康等级
    recent_failures = int(trail["recent_failures"] or 0)
    patrol_age_min = trail["last_patrol_age_min"]
    if recent_failures >= 2:
        health = "alert"
        health_label = "值班告警"
        headline = f"值班连续失败 {recent_failures} 次，请尽快核查"
    elif note_alert:
        health = "warn"
        health_label = "哨兵留意"
        headline = note_alert
    elif patrol_age_min is not None and patrol_age_min > 240 and 9 <= cur.hour <= 22:
        health = "warn"
        health_label = "巡检偏慢"
        headline = f"上次巡检 {trail['last_patrol_hm']}（已隔 {patrol_age_min // 60}h）"
    elif vitals["status"] != "fresh":
        health = "warn"
        health_label = "体征待同步"
        headline = f"值班在线（{trail['last_patrol_hm']}）· 体征待刷新"
    else:
        health = "ok"
        health_label = "哨兵在线"
        headline = f"{trail['last_patrol_hm']} {trail['last_patrol_kind']} · {today_sources} 路源活跃"

    # 拼装自然语音巡检战报（哨兵 + 热点 + 体征）
    spoken: list[str] = []
    if health == "alert":
        spoken.append(f"注意哦，值班哨兵连续失败了{recent_failures}次，建议回电脑看一眼。")
    elif note_alert:
        note_clean = note_alert.replace("…", "")
        if "，" in note_clean and len(note_clean.split("，", 1)[0]) >= 12:
            spoken_note = note_clean.split("，", 1)[0]
        else:
            spoken_note = _clip_display(note_clean, 44, ellipsis="")
        spoken.append(f"哨兵在线，今天{today_sources}路来源捕获了{today_events}条动态，有一条便签提醒你留意：{spoken_note}。")
    else:
        spoken.append(f"哨兵在线，今天{today_sources}路来源一共捕获了{today_events}条动态，最近巡检在{trail['last_patrol_hm']}。")

    if queue:
        spoken_title = _clip_display(queue[0]["title"].replace("…", ""), 32, ellipsis="")
        spoken.append(f"还有{len(queue)}条候选判例等你左滑打分，最新一条是{queue[0]['source']}，{spoken_title}。")

    if vitals["status"] == "fresh":
        hr_s = f"心率{vitals['hr_bpm']}" if vitals["hr_bpm"] is not None else ""
        sit = vitals["sit_minutes"]
        if recently_acked:
            sit_s = "刚刚已经起身活动过啦"
        elif isinstance(sit, int) and sit >= 60:
            sit_s = f"已经连坐{sit}分钟了，记得起身喝口水"
        elif isinstance(sit, int):
            sit_s = f"连坐{sit}分钟状态轻松"
        else:
            sit_s = ""
        v_parts = [p for p in (hr_s, sit_s) if p]
        if v_parts:
            spoken.append("体征方面，" + "，".join(v_parts) + "。")

    speech_text = "".join(spoken)
    audio_hash = hashlib.sha256(speech_text.encode("utf-8")).hexdigest()[:12]

    return {
        "schema_version": 1,
        "server_ts": now_ts,
        "health": health,
        "health_label": health_label,
        "headline": _clip_display(headline, 54),
        "patrol": {
            "last_patrol_hm": trail["last_patrol_hm"],
            "last_patrol_kind": trail["last_patrol_kind"],
            "last_event_hm": last_event_hm,
            "today_events": today_events,
            "today_sources": today_sources,
            "recent_failures": recent_failures,
            "reviewed_today": reviewed_today,
            "has_note_alert": bool(note_alert),
        },
        "vitals": vitals,
        "review_queue": queue,
        "speech_text": speech_text,
        "audio_hash": audio_hash,
    }


async def record_sentinel_review(
    *,
    watch_dir: Path,
    event_id: str,
    source: str,
    title: str,
    verdict: str,
    ntfy_cfg_path: Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """将手腕 2 秒判例打分追加至 watch/wrist-reviews.jsonl，供 watch 夜间复盘吸收进化。"""
    cur = now or now_cst()
    eid = str(event_id or "").strip()[:32]
    ver = str(verdict or "").strip().lower()
    if not eid or ver not in REVIEW_VERDICT_LABELS:
        return {"ok": False, "error": "invalid_review", "ack_line": "无效的判例操作"}

    verdict_zh, ack_line = REVIEW_VERDICT_LABELS[ver]
    clean_src = clip_text(source or "watch", 28)
    clean_title = clip_text(title or eid, 48)
    reviews_path = watch_dir / "wrist-reviews.jsonl"

    record = {
        "ts": int(cur.timestamp()),
        "at": cur.isoformat(timespec="seconds"),
        "event_id": eid,
        "source": clean_src,
        "title": clean_title,
        "verdict": ver,
        "verdict_zh": verdict_zh,
        "channel": "redmi_watch_6",
    }
    def _append_review() -> int:
        reviews_path.parent.mkdir(parents=True, exist_ok=True)
        with open(reviews_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        _, count = _load_reviewed_ids(reviews_path, cur.strftime("%Y-%m-%d"))
        return count

    reviewed_today = await asyncio.to_thread(_append_review)

    if ver == "dig" and ntfy_cfg_path is not None:
        _ = await _send_ntfy_summary(
            ntfy_cfg_path,
            f"啾啾 · 腕上标星深挖 ({clean_src})",
            f"[{eid}] {clean_title}",
        )

    return {
        "ok": True,
        "event_id": eid,
        "verdict": ver,
        "reviewed_today": reviewed_today,
        "ack_line": ack_line,
    }
