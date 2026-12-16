#!/usr/bin/env python3
"""Akashic Wrist 赛博共生体 · 值班透明视界与认知成长引擎（Project Symbiote Phase 2）。

边界约束：
- 对 `watch/`（`log/`、`events/`、`cases.md`、`WATCH.md`、`journal/`、`places.md`、
  `sources/phone-taste.jsonl`、`wrist-reviews.jsonl`、`trail.md`）严格只读，零写入；
- 绝不向手表暴露邮箱地址或长隐私原文，且过滤 Vela MiSans 缺字（非 BMP emoji、`♪`、`✦` 等）；
- 零 LLM 同步阻塞，单次 `GET /mind` 构建 `< 25 ms`、紧凑 JSON 载荷 `< 2.8 KiB`。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
from typing import Any
import weakref

from wrist_brief_service import (
    CST,
    _clean_md_line,
    _clip_display,
    _short_source_label,
    now_cst,
)
from wrist_world_engine import _compute_days_together, _read_places_list

# Match watch/log/YYYY-MM-DD.md decision lines:
# - 17:18 #e5005 [arXiv AI 与 NLP] Title... → inbox｜Reasoning...（deepseek-flash）
# - 16:51 #e4946 [phone.media] 哔哩哔哩 [playing] Title → log（deepseek-flash）
_DECISION_LINE_RE = re.compile(
    r"^-\s+(\d{2}:\d{2})\s+#([a-zA-Z0-9_-]+)\s+\[([^\]]+)\]\s+(.+?)\s*→\s*(log|inbox|wake)(?:\s*[｜|]\s*(.+?))?(?:\s*[（(][^）)]+[）)])?\s*$"
)
_MEMORY_ADD_RE = re.compile(r"^-\s+(\d{2}:\d{2})\s+记忆改动：\+\s*(?:-\s*)?(.+)$")
_MEMORY_DEL_RE = re.compile(r"^-\s+(\d{2}:\d{2})\s+记忆改动：-\s*(?:-\s*)?(.+)$")
_TRAIL_LINE_RE = re.compile(r"^-\s+\[(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\]\s+(.+)$")
_ORDER_TAG_PREFIX_RE = re.compile(r"^-\s*(?:\[[^\]]*\]\s*)*")
_TRAILING_DATE_NOTE_RE = re.compile(r"[（(]\s*20\d{2}-\d{2}-\d{2}[^）)]*[）)]\s*[。.]?\s*$")
_ANY_OLD_DATE_NOTE_RE = re.compile(r"[（(]\s*(20\d{2}-\d{2}-\d{2})(?:[^）)]*)[）)]")
_MODEL_TAIL_RE = re.compile(r"[（(][a-zA-Z0-9._-]+(?:/[a-zA-Z0-9._-]+)?[）)]\s*$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_CASE_DATE_RE = re.compile(r"^-\s+(\d{2}-\d{2})\s+(.+)$")

ACTION_META: dict[str, tuple[str, str]] = {
    "wake": ("已轻推", "wake"),
    "inbox": ("留待看", "inbox"),
    "log": ("已挡噪", "log"),
}

_QA_ANSWERS_LOOP_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()


def _qa_answers_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _QA_ANSWERS_LOOP_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _QA_ANSWERS_LOOP_LOCKS[loop] = lock
    return lock

QA_ANSWER_LABELS: dict[str, tuple[str, str]] = {
    "yes": ("是的", "好耶记下啦 +5★，今晚写进记忆~"),
    "no": ("不是", "收到纠正 +5★，绝不瞎猜啦~"),
    "unsure": ("不清楚", "懂啦看情况 +5★，不死记硬规矩~"),
}

VALID_QA_MOODS = frozenset(
    {"calm", "happy", "care", "study", "shy", "salute", "hungry", "cold", "sleepy", "pout", "music"}
)


def _sanitize_vela_text(text: str) -> str:
    """移除非 BMP Emoji 及 Vela MiSans 缺字符号（如 ♪、✦、➕），脱敏邮箱与手机号。"""
    cleaned = _clean_md_line(text or "")
    cleaned = _EMAIL_RE.sub("邮箱", cleaned)
    cleaned = _PHONE_RE.sub("手机号", cleaned)
    out_chars: list[str] = []
    for ch in cleaned:
        cp = ord(ch)
        if cp > 0xFFFF:
            continue
        if ch in ("♪", "♫", "✦", "✧", "➕", "✨", "🔥", "❄", "🌧", "☀", "⚡", "❤", "♥"):
            continue
        if 0x2600 <= cp <= 0x27BF and ch not in ("★", "✓", "°"):
            continue
        out_chars.append(ch)
    res = re.sub(r"\s+", " ", "".join(out_chars)).strip()
    return res


_EXTRA_SOURCE_LABELS: dict[str, str] = {
    "phone.location": "位置定位",
    "phone.media": "媒体播放",
    "phone.wechat": "微信消息",
    "phone.gmail": "邮件动态",
    "phone.shopping": "快递物流",
    "phone.device": "手机状态",
    "mi_health.posture": "体态久坐",
    "mi_health.sleep": "睡眠同步",
    "mi_health.auth": "健康同步",
    "到点查看": "定时巡检",
}


def _friendly_source_label(raw_src: str) -> str:
    s = raw_src.strip()
    if s in _EXTRA_SOURCE_LABELS:
        return _EXTRA_SOURCE_LABELS[s]
    return _short_source_label(s)


def _source_tone(source: str) -> str:
    s = source.lower()
    if any(k in s for k in ("arxiv", "openai", "codex", "hugging", "claude", "deepseek", "workspace")):
        return "ai"
    if any(k in s for k in ("英雄联盟", "apex", "lol", "steam")):
        return "game"
    if any(k in s for k in ("job", "牛客", "boss", "实习", "delivery", "shopping")):
        return "job"
    return "life"


def _clean_reasoning(raw: str, action: str, short_src: str) -> str:
    txt = _MODEL_TAIL_RE.sub("", (raw or "").strip()).strip()
    txt = _sanitize_vela_text(txt)
    txt = txt.strip("｜|：:，,。 ")
    if not txt:
        if action == "wake":
            return f"这是 {short_src} 的重要实时信号，第一时间轻推提醒你~"
        if action == "inbox":
            return f"挑出 {short_src} 的高价值内容，收进待看等你方便时翻阅~"
        return f"{short_src} 常规背景流水，我安静记下不打扰你~"
    return _clip_display(txt, 108)


def _clean_event_title(raw_title: str, source: str) -> str:
    t = _MODEL_TAIL_RE.sub("", (raw_title or "").strip()).strip()
    t = _sanitize_vela_text(t)
    # Trim redundant "[playing]" / "到点叫我：" prefixes for scannability
    t = re.sub(r"^(到点叫我[：:]\s*)", "", t)
    if not t:
        t = _friendly_source_label(source)
    return _clip_display(t, 44)


def _read_latest_log_file(watch_dir: Path, cur: datetime) -> tuple[str, list[str]]:
    log_dir = watch_dir / "log"
    today_str = cur.strftime("%Y-%m-%d")
    yest_str = (cur - timedelta(days=1)).strftime("%Y-%m-%d")
    for day_str in (today_str, yest_str):
        p = log_dir / f"{day_str}.md"
        if p.exists():
            try:
                lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
                if lines:
                    return day_str, lines
            except OSError:
                continue
    return today_str, []


def _humanize_memory_addition(raw_text: str) -> str:
    """将 MEMORY.md 新增条文转为第一人称手腕可读短句（<= 102 视觉单位，约 51 汉字）。"""
    txt = (raw_text or "").strip()
    txt = _TRAILING_DATE_NOTE_RE.sub("", txt).strip()
    txt = re.sub(r"[；;。]?\s*时区(?:为)?[^；;。]*Asia/Shanghai[^；;。]*", "", txt)
    txt = re.sub(r"`[^`]{12,}`", "", txt)
    txt = txt.replace("`", "")
    txt = re.sub(r"（如[^）]{1,12}）", "", txt)
    txt = txt.replace("用户觉得尬", "不让你尬")
    txt = re.sub(r"^(用户明确要求|用户要求|用户希望助手|用户希望|用户偏好|用户觉得|用户)\s*", "", txt)
    txt = txt.replace("不要在聊天里补发更正消息", "别补发更正")
    txt = _sanitize_vela_text(txt).strip("；;。 ")
    return _clip_display(txt, 102)


def _memory_norm_stem(raw_text: str) -> str:
    s = _humanize_memory_addition(raw_text)
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", s).lower()
    return s[:10]


def _parse_watch_log(lines: list[str], log_day: str = "") -> dict[str, Any]:
    total = 0
    silenced = 0
    inbox_cnt = 0
    wake_cnt = 0
    sources: set[str] = set()
    tick_hms: set[str] = set()
    last_patrol_hm = "--:--"
    last_dream_hm = ""
    memory_adds: list[tuple[int, int, dict[str, str]]] = []
    seen_mem_txt: set[str] = set()
    all_entries: list[dict[str, Any]] = []

    removed_stems: set[str] = set()
    for raw in lines:
        m_del = _MEMORY_DEL_RE.match(raw.strip())
        if m_del:
            stem = _memory_norm_stem(m_del.group(2))
            if len(stem) >= 5:
                removed_stems.add(stem[:6])

    for raw in lines:
        line = raw.strip()
        if not line.startswith("- "):
            continue
        m_hm = re.match(r"^-\s+(\d{2}:\d{2})\s+(.*)$", line)
        if m_hm:
            hm_val = m_hm.group(1)
            rest_val = m_hm.group(2)
            if any(k in rest_val for k in ("值班模型", "每日复盘", "整理记忆", "对话收尾", "待看列表", "叫醒主 Agent")):
                last_patrol_hm = hm_val
                tick_hms.add(hm_val)
            if "整理记忆" in rest_val or "每日复盘" in rest_val:
                if "没有跑起来" not in rest_val and "failed" not in rest_val.lower():
                    last_dream_hm = hm_val

        m_mem = _MEMORY_ADD_RE.match(line)
        if m_mem:
            hm_m, body_m = m_mem.group(1), m_mem.group(2).strip()
            # Filter out older MEMORY.md lines re-emitted during compaction/block edits
            date_notes = _ANY_OLD_DATE_NOTE_RE.findall(body_m)
            dated_today = bool(log_day and log_day in date_notes)
            if date_notes and log_day and not dated_today:
                continue
            if "<EMAIL>" in body_m or "邮箱是" in body_m:
                continue
            if not dated_today:
                stem = _memory_norm_stem(body_m)
                if len(stem) >= 6 and stem[:6] in removed_stems:
                    continue
            clean_m = _humanize_memory_addition(body_m)
            if len(clean_m) >= 8 and clean_m not in seen_mem_txt:
                seen_mem_txt.add(clean_m)
                prio_m = 2 if dated_today else 1
                memory_adds.append(
                    (
                        prio_m,
                        len(memory_adds),
                        {
                            "date": f"{hm_m} 对话",
                            "tag": "今日新记",
                            "tone": "new",
                            "lesson": clean_m,
                            "source": "源自 MEMORY.md · 轻点翻看近况画像",
                        },
                    )
                )
            continue

        m = _DECISION_LINE_RE.match(line)
        if not m:
            continue
        hm, eid, raw_src, raw_title, action, raw_reason = m.groups()
        last_patrol_hm = hm
        tick_hms.add(hm)
        total += 1
        sources.add(raw_src.strip())
        if action == "wake":
            wake_cnt += 1
        elif action == "inbox":
            inbox_cnt += 1
        else:
            silenced += 1

        short_src = _friendly_source_label(raw_src.strip())
        reason_clean = _MODEL_TAIL_RE.sub("", (raw_reason or "").strip()).strip()
        has_rich_reason = len(reason_clean) >= 6
        action_label, action_key = ACTION_META.get(action, ("已挡噪", "log"))
        all_entries.append(
            {
                "id": eid[:12],
                "hm": hm,
                "source": _clip_display(_sanitize_vela_text(short_src), 14, ellipsis=""),
                "raw_source": raw_src.strip(),
                "action": action_key,
                "action_label": action_label,
                "tone": _source_tone(raw_src),
                "title": _clean_event_title(raw_title, raw_src),
                "thought": _clean_reasoning(raw_reason or "", action, short_src),
                "_rich": has_rich_reason,
                "_order": total,
            }
        )

    # Pick up to 5 highest-signal, diverse recent thought bubbles:
    # Always try to include recent wake + inbox gems + recent meaningful log decisions,
    # avoiding 5 identical Bilibili/arXiv clones.
    selected: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    src_counts: dict[str, int] = {}

    def _try_add(entry: dict[str, Any], max_per_src: int = 2) -> bool:
        if len(selected) >= 5 or entry["id"] in used_ids:
            return False
        skey = entry["raw_source"]
        if src_counts.get(skey, 0) >= max_per_src:
            return False
        used_ids.add(entry["id"])
        src_counts[skey] = src_counts.get(skey, 0) + 1
        selected.append(entry)
        return True

    # Pass 1: latest wake (up to 1) & latest inbox (up to 2)
    for entry in reversed(all_entries):
        if entry["action"] == "wake" and entry["_rich"]:
            if _try_add(entry, max_per_src=1):
                break
    inbox_added = 0
    for entry in reversed(all_entries):
        if entry["action"] == "inbox" and entry["_rich"]:
            if _try_add(entry, max_per_src=2):
                inbox_added += 1
                if inbox_added >= 2:
                    break
    # Pass 2: latest meaningful log decisions with rich Chinese thoughts (diverse sources)
    for entry in reversed(all_entries):
        if len(selected) >= 5:
            break
        if entry["_rich"] and entry["action"] == "log":
            _try_add(entry, max_per_src=1)
    # Pass 3: fill any remaining slots with any recent entries
    for entry in reversed(all_entries):
        if len(selected) >= 5:
            break
        _try_add(entry, max_per_src=2)

    # Order selected newest-first by original log order
    selected.sort(key=lambda e: int(e["_order"]), reverse=True)
    decisions = [
        {
            "id": e["id"],
            "hm": e["hm"],
            "source": e["source"],
            "action": e["action"],
            "action_label": e["action_label"],
            "tone": e["tone"],
            "title": e["title"],
            "thought": e["thought"],
        }
        for e in selected
    ]

    memory_adds.sort(key=lambda x: (x[0], x[1]), reverse=True)
    quiet_pct = int(round(silenced / total * 100)) if total > 0 else 100
    return {
        "captured": total,
        "silenced": silenced,
        "inbox": inbox_cnt,
        "nudged": wake_cnt,
        "sources_count": len(sources),
        "patrol_rounds": len(tick_hms),
        "quiet_pct": quiet_pct,
        "last_patrol_hm": last_patrol_hm,
        "last_dream_hm": last_dream_hm,
        "memory_adds": [item for _, _, item in memory_adds[:2]],
        "decisions": decisions,
    }


def _count_watch_rules(watch_dir: Path) -> tuple[int, int, int]:
    """统计 watch/WATCH.md 中的叫醒嘱托与留意规则条数。"""
    wpath = watch_dir / "WATCH.md"
    if not wpath.exists():
        return 0, 0, 0
    section = ""
    wake_n = 0
    care_n = 0
    try:
        for raw in wpath.read_text(encoding="utf-8", errors="replace").splitlines():
            s = raw.strip()
            if s.startswith("## "):
                section = s[3:].strip()
                continue
            if s.startswith("- "):
                if "静默采集" in s and "不打扰" in s:
                    continue
                if "叫醒" in section:
                    wake_n += 1
                elif "留意" in section:
                    care_n += 1
    except OSError:
        return 0, 0, 0
    return wake_n + care_n, wake_n, care_n


def _infer_case_tag(body: str) -> str:
    low = body.lower()
    if "openai" in low:
        return "资讯去重"
    if "拼多多" in body or "shopping" in low or "快递签收" in body:
        return "快递补报"
    if "外卖" in body or "delivery" in low:
        return "外卖护航"
    if "天气" in body or "ambient-today" in low or "小雨" in body or "降温" in body:
        return "变天关心"
    if "微信" in body or "转账" in body or "wechat" in low:
        return "微信边界"
    if "gmail" in low or "退信" in body:
        return "邮箱降噪"
    if "牛客" in body:
        return "面经筛噪"
    if "arxiv" in low:
        return "论文精选"
    if "审查" in body:
        return "人审品味"
    return "成长判例"


def _distill_case_lesson(body: str) -> str:
    # Remove raw event IDs (#e1234/#e5678) and parenthetical meta prefix before the colon
    s = re.sub(r"#[a-zA-Z0-9_-]+(?:/#[a-zA-Z0-9_-]+)*", "", body)
    # Prefer explicit "判例：" takeaway if present
    if "判例：" in s:
        core = s.split("判例：", 1)[1]
    else:
        m_split = re.search(r"^[（(][^）)]*[）)]\s*[：:]\s*(.+)$", s.strip())
        if m_split:
            core = m_split.group(1)
        elif "：" in s:
            head, tail = s.split("：", 1)
            core = tail if len(tail.strip()) >= 14 else s
        else:
            core = s
    # Drop long parenthetical implementation details like (`watch/cache/...`)
    core = re.sub(r"（[^）]{18,}）", "", core)
    core = re.sub(r"\([^)]{18,}\)", "", core)
    core = _sanitize_vela_text(core)
    return _clip_display(core, 108)


def _read_optional_symbiote_diary(
    watch_dir: Path,
    cases_mtime: float,
    max_items: int = 5,
) -> list[dict[str, str]]:
    """可选读取 watch/symbiote-diary.json（第一人称夜间润色手账）；缺失、陈旧或坏格式时静默回退快路径。"""
    dpath = watch_dir / "symbiote-diary.json"
    if not dpath.exists():
        return []
    try:
        if cases_mtime > 0 and dpath.stat().st_mtime + 1.0 < cases_mtime:
            return []
        raw_obj = json.loads(dpath.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []

    items_raw: Any = raw_obj
    if isinstance(raw_obj, dict):
        items_raw = (
            raw_obj.get("milestones")
            or raw_obj.get("memories")
            or raw_obj.get("entries")
            or raw_obj.get("items")
            or []
        )
    if not isinstance(items_raw, list):
        return []

    out: list[dict[str, str]] = []
    for entry in items_raw:
        if not isinstance(entry, dict):
            continue
        raw_date = str(entry.get("date") or "").strip()
        m_dt = re.search(r"(\d{2})[-/](\d{2})$", raw_date)
        norm_date = f"{m_dt.group(1)}/{m_dt.group(2)}" if m_dt else _clip_display(_sanitize_vela_text(raw_date), 8, ellipsis="")
        raw_tag = _sanitize_vela_text(str(entry.get("tag") or "记在心上"))
        raw_txt = _sanitize_vela_text(str(entry.get("lesson") or entry.get("text") or ""))
        if not raw_txt:
            continue
        out.append(
            {
                "date": norm_date or "--/--",
                "tag": _clip_display(raw_tag or "记在心上", 12, ellipsis=""),
                "tone": str(entry.get("tone") or "diary"),
                "lesson": _clip_display(raw_txt, 88),
                "source": _sanitize_vela_text(str(entry.get("source") or "源自夜间 Dream 整理 · 轻点翻页"))[:34],
            }
        )
        if len(out) >= max_items:
            break
    return out


def _distill_recent_qa_cards(watch_dir: Path, max_items: int = 2) -> list[dict[str, str]]:
    """把最近腕上亲手回答 yes/no 的问答提炼为第一人称已印证卡片，让第 2 屏答完第 3 屏立即可见。"""
    apath = watch_dir / "wrist-answers.jsonl"
    if not apath.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        for raw in apath.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict) and obj.get("answer") in ("yes", "no"):
                rows.append(obj)
    except OSError:
        return []

    cards: list[dict[str, str]] = []
    seen_q: set[str] = set()
    for obj in reversed(rows):
        qid = str(obj.get("question_id") or "")
        if qid in seen_q:
            continue
        seen_q.add(qid)
        ans = str(obj.get("answer") or "yes")
        raw_q = _sanitize_vela_text(str(obj.get("question") or "")).rstrip("？?~。 ")
        tag_raw = _sanitize_vela_text(str(obj.get("tag") or "腕上问答")) or "腕上问答"
        at_str = str(obj.get("at") or "")
        m_hm = re.search(r"T(\d{2}:\d{2})", at_str)
        meta_dt = f"{m_hm.group(1)} {tag_raw[:4]}" if m_hm else tag_raw[:8]

        if not raw_q:
            continue
        # Strip interrogative wrappers so the sentence reads naturally as a confirmed memory
        stmt = raw_q
        stmt = re.sub(r"是不是", "", stmt)
        stmt = re.sub(r"(好吗|对不对|是吗|吗)$", "", stmt).strip("，, ")
        prefix = "已确认：" if ans == "yes" else "记正啦（并非）："
        cards.append(
            {
                "date": meta_dt,
                "tag": "腕上印证",
                "tone": "qa",
                "lesson": _clip_display(prefix + stmt + "~", 102),
                "source": "源自腕上问答 · 今晚 Dream 并入记忆",
            }
        )
        if len(cards) >= max_items:
            break
    return cards


def _read_user_current_slices(watch_dir: Path) -> tuple[int, list[dict[str, str]]]:
    """只读提取 memory/topics/user-current.md（ADR 0165 Dream 画像）中的在等岗位数与近况切片。"""
    candidates = (
        watch_dir / "user-current.md",
        watch_dir.parent / "memory" / "topics" / "user-current.md",
    )
    upath: Path | None = None
    for cand in candidates:
        if cand.is_file():
            upath = cand
            break
    if upath is None:
        return 0, []

    try:
        raw_text = upath.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0, []

    # Strip YAML frontmatter
    if raw_text.lstrip().startswith("---\n"):
        stripped = raw_text.lstrip()
        end_idx = stripped.find("\n---\n", 4)
        if end_idx != -1:
            raw_text = stripped[end_idx + 5 :]

    job_waiting_n = 0
    m_jobs = re.search(r"(\d+)\s*家(?:已投岗位|公司在等回复)", raw_text)
    if m_jobs:
        try:
            job_waiting_n = int(m_jobs.group(1))
        except ValueError:
            job_waiting_n = 0

    slices: list[dict[str, str]] = []
    for raw_ln in raw_text.splitlines():
        ln = raw_ln.strip()
        if not ln.startswith("- "):
            continue
        body = ln[2:].strip()
        # Drop trailing citation block "（12-01 至 12-16 ...）"
        body = re.sub(r"[（(][^）)]*(?:跨会话|时间线|见闻|仓库核查)[^）)]*[）)]\s*[。.]?\s*$", "", body)
        body = body.replace("`", "")
        if "作息与日常节律" in body or "长夜型" in body:
            m_rhy = re.search(r"他仍是([^：:。；;]+)", body)
            core = (
                f"你是{m_rhy.group(1).strip()}，白天常驻创客空间推进求职与科研~"
                if m_rhy
                else body.split("。", 1)[0]
            )
            slices.append(
                {
                    "date": "近况画像",
                    "tag": "作息节律",
                    "tone": "portrait",
                    "lesson": _clip_display(_sanitize_vela_text(core), 102),
                    "source": "源自 user-current.md · Dream 画像",
                }
            )
        elif "两条主线" in body or ("求职" in body and "科研" in body):
            core = "眼下并行研二科研与后端/Agent 练手投递，口径只谈吃透的核心模块~"
            if job_waiting_n > 0:
                core = f"并行研二科研与后端/Agent 练手投递，{job_waiting_n} 家在等 HR 真人回复~"
            slices.append(
                {
                    "date": "近况画像",
                    "tag": "近期主线",
                    "tone": "portrait",
                    "lesson": _clip_display(_sanitize_vela_text(core), 102),
                    "source": "源自 user-current.md · Dream 画像",
                }
            )
        elif "对助手的期待" in body or "机械打扰" in body:
            core = "偏爱清爽克制的陪伴，反感机械打卡闹钟，重生活节点上自然的惦记~"
            slices.append(
                {
                    "date": "近况画像",
                    "tag": "相处分寸",
                    "tone": "portrait",
                    "lesson": _clip_display(_sanitize_vela_text(core), 102),
                    "source": "源自 user-current.md · Dream 画像",
                }
            )
    return job_waiting_n, slices[:3]


def _parse_watching_orders(watch_dir: Path, job_waiting_n: int = 0, max_items: int = 6) -> list[dict[str, str]]:
    """只读解析 watch/WATCH.md「叫醒我」，提炼手腕一眼可读的「正替你盯着」清单。"""
    wpath = watch_dir / "WATCH.md"
    if not wpath.exists():
        return []
    raw_orders: list[str] = []
    in_wake = False
    try:
        for raw in wpath.read_text(encoding="utf-8", errors="replace").splitlines():
            s = raw.strip()
            if s.startswith("## "):
                in_wake = "叫醒" in s
                continue
            if in_wake and s.startswith("- "):
                raw_orders.append(s)
    except OSError:
        return []

    items: list[dict[str, str]] = []
    seen_titles: set[str] = set()

    def _add(title: str, chip: str, tone: str, priority: int) -> None:
        t_clean = _clip_display(_sanitize_vela_text(title), 36)
        if not t_clean or t_clean in seen_titles:
            return
        seen_titles.add(t_clean)
        items.append(
            {
                "title": t_clean,
                "chip": _clip_display(_sanitize_vela_text(chip), 8, ellipsis="") or "嘱托",
                "tone": tone,
                "_prio": str(priority),
            }
        )

    for raw in raw_orders:
        # Skip internal silent-collection maintenance orders
        if "静默采集" in raw and "不打扰" in raw:
            continue
        body = _ORDER_TAG_PREFIX_RE.sub("", raw).replace("**", "").replace("`", "").strip()
        low = body.lower()
        if "phone.job" in low or ("hr" in low and ("回复" in body or "面试" in body)):
            t = f"{job_waiting_n} 家已投岗位 · 等 HR 真人回复" if job_waiting_n > 0 else "已投岗位 · 等 HR 真人回复约面"
            _add(t, "BOSS", "green", 1)
        elif "ambient-today" in low or ("降雨" in body or "降雪" in body or "降温" in body):
            _add("明晚雨雪或降温 · 睡前提醒", "天气", "blue", 2)
        elif "通行证" in body or ("apex" in low and "赛季" in body):
            _add("Apex 赛季与通行证切换公告", "Apex", "violet", 3)
        elif "openai" in low and "gpt" in low:
            _add("OpenAI 新 GPT 模型正式发布", "AI", "violet", 4)
        elif "英雄联盟" in body or "apex" in low:
            _add("LoL / Apex 大版本重要更新", "游戏", "gold", 5)
        elif "周报" in body:
            _add("周日晚若未提周报 · 顺口提醒", "周日", "gold", 6)
        elif "mi_health.auth" in low or "凭据失效" in body:
            _add("小米健康云授权到期提醒续期", "健康", "blue", 7)
        else:
            core = re.sub(r"^到点叫我[：:]\s*", "", body)
            core = core.split("时叫我", 1)[0].split("：", 1)[0]
            core = re.sub(r"（[^）]*）", "", core).strip()
            _add(core[:18], "嘱托", "violet", 8)

    items.sort(key=lambda x: int(x.get("_prio", "9")))
    return [{k: v for k, v in it.items() if k != "_prio"} for it in items[:max_items]]


def _parse_trail_insights(watch_dir: Path) -> tuple[str, list[str]]:
    """只读解析 watch/trail.md，提取最近一次整理记忆时间与最多 3 条高价值后台足迹短句。"""
    tpath = watch_dir / "trail.md"
    if not tpath.exists():
        return "", []
    try:
        lines = [ln.strip() for ln in tpath.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip().startswith("- [")]
    except OSError:
        return "", []

    last_dream_hm = ""
    scored: list[tuple[int, int, str]] = []
    for idx, ln in enumerate(lines[-24:]):
        m = _TRAIL_LINE_RE.match(ln)
        if not m:
            continue
        _day, hm, rest = m.group(1), m.group(2), m.group(3)
        parts = [p.strip() for p in rest.split("｜") if p.strip()]
        if not parts:
            continue
        label = parts[0]
        went = ""
        said = ""
        changed = ""
        for p in parts[1:]:
            if p.startswith("去过："):
                went = p[3:].strip()
            elif p.startswith("对他说："):
                said = p[4:].strip()
            elif p.startswith("改了："):
                changed = p[3:].strip()

        if ("整理记忆" in label or "每日复盘" in label) and "没做完" not in label:
            last_dream_hm = hm

        summary = ""
        prio = 1
        if "补投" in said:
            m_co = re.search(
                r"的([^\s「（(，,：:]{2,10})(?:「[^」]{1,28}」)?(?:（[^）]{1,24}）|\([^)]{1,24}\))?[^。；;]{0,8}?补投",
                said,
            )
            co = m_co.group(1) if m_co else "待投岗位"
            summary = f"{hm} 趁手机在线补投{co}已送达"
            prio = 5
        elif "整理记忆" in label:
            summary = f"{hm} 整理记忆 · 更新近况画像与嘱托"
            prio = 4
        elif "每日复盘" in label:
            summary = f"{hm} 每日复盘 · 巡检代码仓与信息源"
            prio = 4
        elif "待看列表" in label and went and went != "没有出门":
            first_sites = [w.split(".")[0].replace("gw-c", "nowcoder") for w in went.split("、") if "." in w][:2]
            site_str = "/".join(first_sites) if first_sites else went.split("、")[0][:10]
            summary = f"{hm} 夜巡探访 {site_str} 等信息源"
            prio = 3
        elif changed:
            first_f = changed.split("、")[0]
            summary = f"{hm} 后台维护 {first_f}"
            prio = 3
        elif "叫醒主 Agent" in label and said:
            if "走两步" in said or "挪窝" in said:
                summary = f"{hm} 久坐看护 · 轻推提醒起身接热水"
                prio = 2
            elif "睡" in said and ("雪" in said or "雨" in said or "度" in said):
                summary = f"{hm} 晨醒看护 · 结合睡眠与天气问候"
                prio = 2

        if summary:
            clean_s = "后台足迹：" + _clip_display(_sanitize_vela_text(summary), 44)
            scored.append((prio, idx, clean_s))

    # Pick top 3 diverse footprints (highest priority + newest), then sort newest-first
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    chosen: list[tuple[int, str]] = []
    seen_prefix: set[str] = set()
    for _prio, idx, txt in scored:
        kind_key = txt[5:12]
        if kind_key in seen_prefix:
            continue
        seen_prefix.add(kind_key)
        chosen.append((idx, txt))
        if len(chosen) >= 3:
            break
    chosen.sort(key=lambda x: x[0], reverse=True)
    return last_dream_hm, [t for _, t in chosen]


def _parse_cases_milestones(watch_dir: Path, max_items: int = 5) -> tuple[int, list[dict[str, str]]]:
    cpath = watch_dir / "cases.md"
    cases_mtime = 0.0
    parsed: list[dict[str, str]] = []
    if cpath.exists():
        try:
            cases_mtime = cpath.stat().st_mtime
            for raw in cpath.read_text(encoding="utf-8", errors="replace").splitlines():
                s = raw.strip()
                m = _CASE_DATE_RE.match(s)
                if not m:
                    continue
                date_str, body = m.group(1), m.group(2).strip()
                parsed.append(
                    {
                        "date": date_str.replace("-", "/"),
                        "tag": _infer_case_tag(body),
                        "tone": "case",
                        "lesson": _distill_case_lesson(body),
                        "source": "源自 watch/cases.md · 值班判例",
                    }
                )
        except OSError:
            parsed = []

    total = len(parsed)
    fast_milestones = list(reversed(parsed))[:max_items]
    diary_milestones = _read_optional_symbiote_diary(watch_dir, cases_mtime, max_items=max_items)
    if not diary_milestones:
        return total, fast_milestones

    merged = list(diary_milestones)
    seen_keys = {(m["date"], m["tag"]) for m in merged}
    for fm in fast_milestones:
        if len(merged) >= max_items:
            break
        if (fm["date"], fm["tag"]) not in seen_keys:
            merged.append(fm)
            seen_keys.add((fm["date"], fm["tag"]))
    return total, merged[:max_items]


def _count_wrist_reviews(watch_dir: Path) -> int:
    rpath = watch_dir / "wrist-reviews.jsonl"
    if not rpath.exists():
        return 0
    cnt = 0
    try:
        for raw in rpath.read_text(encoding="utf-8", errors="replace").splitlines():
            if raw.strip():
                cnt += 1
    except OSError:
        return 0
    return cnt


def _infer_qa_mood_and_tone(tag: str, question: str, explicit_mood: str) -> tuple[str, str]:
    merged = f"{tag} {question}".lower()
    mood = explicit_mood.strip().lower()
    if mood not in VALID_QA_MOODS:
        if any(k in merged for k in ("作息", "熬夜", "睡", "早起", "午睡", "夜里")):
            mood = "sleepy"
        elif any(k in merged for k in ("饮食", "口味", "外卖", "吃", "辣", "夜宵", "饭", "奶茶")):
            mood = "hungry"
        elif any(k in merged for k in ("歌", "音乐", "耳机", "旋律", "女声")):
            mood = "music"
        elif any(k in merged for k in ("复习", "求职", "科研", "代码", "笔记", "项目", "面试")):
            mood = "study"
        elif any(k in merged for k in ("打扰", "提醒", "震", "组会", "边界", "分寸")):
            mood = "care"
        else:
            mood = "shy"

    if mood in ("hungry",):
        tone = "food"
    elif mood in ("study", "music"):
        tone = "ai"
    elif mood in ("sleepy", "cold"):
        tone = "rest"
    else:
        tone = "care"
    return mood, tone


def _load_qa_answers_stats(watch_dir: Path, today_str: str) -> tuple[set[str], int, int]:
    """只读统计 watch/wrist-answers.jsonl 中已答题目 ID、今日答题数与累计答题数。"""
    apath = watch_dir / "wrist-answers.jsonl"
    answered_ids: set[str] = set()
    answered_today = 0
    if not apath.exists():
        return answered_ids, 0, 0
    try:
        for raw in apath.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            qid = str(obj.get("question_id") or "").strip()
            if not qid or qid in answered_ids:
                continue
            answered_ids.add(qid)
            at_str = str(obj.get("at") or "")
            if at_str.startswith(today_str):
                answered_today += 1
    except OSError:
        return set(), 0, 0
    return answered_ids, answered_today, len(answered_ids)


def _read_pending_questions(
    watch_dir: Path,
    answered_ids: set[str],
    cur: datetime,
    max_items: int = 6,
) -> list[dict[str, str]]:
    """只读加载 watch/wrist-questions.json 中尚未回答且未过期的动态问题（零硬编码题库）。"""
    qpath = watch_dir / "wrist-questions.json"
    if not qpath.exists():
        return []
    try:
        raw_obj = json.loads(qpath.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []

    raw_list: Any = raw_obj
    if isinstance(raw_obj, dict):
        raw_list = raw_obj.get("questions") or raw_obj.get("items") or []
    if not isinstance(raw_list, list):
        return []

    now_ts = int(cur.timestamp())
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        qid = str(item.get("id") or item.get("question_id") or "").strip()[:36]
        if not qid or qid in answered_ids or qid in seen:
            continue
        exp_raw = str(item.get("expires_at") or "").strip()
        if exp_raw:
            try:
                exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
                if int(exp_dt.timestamp()) <= now_ts:
                    continue
            except Exception:
                pass
        q_txt = _sanitize_vela_text(str(item.get("question") or item.get("text") or ""))
        if not q_txt:
            continue
        tag_txt = _sanitize_vela_text(str(item.get("tag") or "小好奇")) or "小好奇"
        ctx_txt = _sanitize_vela_text(str(item.get("context") or item.get("reason") or ""))
        mood, tone = _infer_qa_mood_and_tone(tag_txt, q_txt, str(item.get("mood") or ""))
        seen.add(qid)
        out.append(
            {
                "id": qid,
                "tag": _clip_display(tag_txt, 12, ellipsis=""),
                "mood": mood,
                "tone": tone,
                "question": _clip_display(q_txt, 92),
                "context": _clip_display(ctx_txt, 38) if ctx_txt else "想一点点更懂你的日常偏好~",
            }
        )
        if len(out) >= max_items:
            break
    return out


def _record_qa_answer_sync(
    *,
    watch_dir: Path,
    qid: str,
    ans: str,
    question: str,
    tag: str,
    context: str,
    request_id: str,
    cur: datetime,
) -> dict[str, Any]:
    today_str = cur.strftime("%Y-%m-%d")
    answer_zh, ack_line = QA_ANSWER_LABELS[ans]

    answered_ids, answered_today, answered_total = _load_qa_answers_stats(watch_dir, today_str)
    if qid in answered_ids:
        return {
            "ok": True,
            "duplicate": True,
            "question_id": qid,
            "answer": ans,
            "answered_today": answered_today,
            "answered_total": answered_total,
            "ack_line": ack_line,
        }

    # Enrich question text/tag/context from wrist-questions.json if omitted by thin watch request
    q_txt = _sanitize_vela_text(question)
    tag_txt = _sanitize_vela_text(tag)
    ctx_txt = _sanitize_vela_text(context)
    qpath = watch_dir / "wrist-questions.json"
    if (not q_txt or not tag_txt) and qpath.exists():
        try:
            q_obj = json.loads(qpath.read_text(encoding="utf-8", errors="replace"))
            q_items = q_obj.get("questions", []) if isinstance(q_obj, dict) else q_obj
            if isinstance(q_items, list):
                for it in q_items:
                    if isinstance(it, dict) and str(it.get("id") or "").strip() == qid:
                        if not q_txt:
                            q_txt = _sanitize_vela_text(str(it.get("question") or ""))
                        if not tag_txt:
                            tag_txt = _sanitize_vela_text(str(it.get("tag") or ""))
                        if not ctx_txt:
                            ctx_txt = _sanitize_vela_text(str(it.get("context") or ""))
                        break
        except Exception:
            pass

    record: dict[str, Any] = {
        "ts": int(cur.timestamp()),
        "at": cur.isoformat(timespec="seconds"),
        "question_id": qid,
        "tag": _clip_display(tag_txt or "小好奇", 20, ellipsis=""),
        "question": _clip_display(q_txt or qid, 140),
        "answer": ans,
        "answer_zh": answer_zh,
        "channel": "redmi_watch_6",
    }
    if ctx_txt:
        record["context"] = _clip_display(ctx_txt, 80)
    if request_id:
        record["request_id"] = str(request_id).strip()[:48]

    apath = watch_dir / "wrist-answers.jsonl"
    apath.parent.mkdir(parents=True, exist_ok=True)
    with open(apath, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())

    return {
        "ok": True,
        "duplicate": False,
        "question_id": qid,
        "answer": ans,
        "answered_today": answered_today + 1,
        "answered_total": answered_total + 1,
        "ack_line": ack_line,
    }


async def record_qa_answer(
    *,
    watch_dir: Path,
    question_id: str,
    answer: str,
    question: str = "",
    tag: str = "",
    context: str = "",
    request_id: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """将用户在手表第 2 屏回答的 yes/no/unsure 幂等追加至 watch/wrist-answers.jsonl，供夜间复盘与 Dream 吸收。"""
    cur = now or now_cst()
    qid = str(question_id or "").strip()[:36]
    ans = str(answer or "").strip().lower()
    if not qid or ans not in QA_ANSWER_LABELS:
        return {"ok": False, "error": "invalid_qa_answer", "ack_line": "无效的回答选项"}

    async with _qa_answers_lock():
        return await asyncio.to_thread(
            _record_qa_answer_sync,
            watch_dir=watch_dir,
            qid=qid,
            ans=ans,
            question=question,
            tag=tag,
            context=context,
            request_id=request_id,
            cur=cur,
        )


def _build_taste_line(watch_dir: Path, places: list[str]) -> str:
    """从真实 phone-taste.jsonl 与 places.md 提炼一句话「她记住的你」。"""
    artists: list[str] = []
    has_bili_game = False
    has_bili_ai = False
    tpath = watch_dir / "sources" / "phone-taste.jsonl"
    if tpath.exists():
        try:
            for raw in tpath.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                title = str(obj.get("title") or "")
                text = str(obj.get("text") or "")
                merged = f"{title} {text}"
                if "Apple Music" in title and " - " in title:
                    art = title.split(" - ", 1)[1].strip()
                    if art and art not in artists:
                        artists.append(art)
                if any(k in merged for k in ("英雄联盟", "佐伊", "滑板鞋", "Apex", "上单")):
                    has_bili_game = True
                if any(k in merged for k in ("Agent", "子代理", "AI", "GPT", "Claude")):
                    has_bili_ai = True
        except OSError:
            pass

    bits: list[str] = []
    if places:
        short_p = [p.replace("安大", "") if len(p) >= 4 else p for p in places[:2]]
        bits.append("/".join(short_p))
    if artists:
        bits.append("爱听" + "/".join(artists[:2]))
    if has_bili_game and has_bili_ai:
        bits.append("AI与游戏")
    elif has_bili_ai:
        bits.append("AI工程")
    elif has_bili_game:
        bits.append("游戏视频")

    if not bits:
        return "正在一点点熟悉你的日常作息与品味~"
    return _clip_display(" · ".join(bits), 40)


def _assemble_plan1_milestones(
    *,
    diary_milestones: list[dict[str, str]],
    memory_adds: list[dict[str, str]],
    qa_cards: list[dict[str, str]],
    portrait_cards: list[dict[str, str]],
    case_fallbacks: list[dict[str, str]],
    max_items: int = 5,
) -> list[dict[str, str]]:
    """按『夜间润色手账 / 今日 MEMORY 新记 / 腕上新印证 / Dream 近况画像』组装第 3 屏核心认知卡。"""
    merged: list[dict[str, str]] = []
    seen_lessons: set[str] = set()

    def _push_all(seq: list[dict[str, str]]) -> None:
        for item in seq:
            if len(merged) >= max_items:
                return
            les = str(item.get("lesson") or "").strip()
            if not les or les in seen_lessons:
                continue
            seen_lessons.add(les)
            merged.append(
                {
                    "date": str(item.get("date") or "--/--"),
                    "tag": str(item.get("tag") or "记在心上"),
                    "tone": str(item.get("tone") or "diary"),
                    "lesson": les,
                    "source": str(item.get("source") or "源自近况记忆 · 轻点翻页"),
                }
            )

    # Preserve symbiote-diary.json #0 slot when fresh (keeps v0.15/v0.16 contract),
    # while surfacing today's brand-new MEMORY.md additions, Q&A confirmations, and Dream portrait!
    _push_all(diary_milestones[:1])
    _push_all(memory_adds)
    _push_all(diary_milestones[1:])
    _push_all(qa_cards)
    _push_all(portrait_cards)
    if len(merged) < 3:
        _push_all(case_fallbacks)
    return merged[:max_items]


def build_mind_payload(
    *,
    watch_dir: Path,
    now: datetime | None = None,
) -> dict[str, Any]:
    """构建 GET /mind（方案 1：懂你也在替你盯 · 真实 watch 记忆改动/画像 + 在盯嘱托 + 守夜足迹）。"""
    cur = now or now_cst()
    now_ts = int(cur.timestamp())

    log_day, log_lines = _read_latest_log_file(watch_dir, cur)
    parsed_log = _parse_watch_log(log_lines, log_day=log_day)
    rules_total, wake_rules, care_rules = _count_watch_rules(watch_dir)
    cases_total, case_milestones = _parse_cases_milestones(watch_dir, max_items=5)
    cpath = watch_dir / "cases.md"
    cases_mtime = cpath.stat().st_mtime if cpath.exists() else 0.0
    diary_milestones = _read_optional_symbiote_diary(watch_dir, cases_mtime, max_items=3)
    qa_cards = _distill_recent_qa_cards(watch_dir, max_items=2)
    job_waiting_n, portrait_cards = _read_user_current_slices(watch_dir)
    watching_items = _parse_watching_orders(watch_dir, job_waiting_n=job_waiting_n, max_items=6)
    trail_dream_hm, trail_items = _parse_trail_insights(watch_dir)

    milestones = _assemble_plan1_milestones(
        diary_milestones=diary_milestones,
        memory_adds=parsed_log["memory_adds"],
        qa_cards=qa_cards,
        portrait_cards=portrait_cards,
        case_fallbacks=case_milestones,
        max_items=5,
    )

    days_together = _compute_days_together(watch_dir, cur)
    places = _read_places_list(watch_dir)
    reviews_total = _count_wrist_reviews(watch_dir)
    answered_ids, qa_today, qa_total = _load_qa_answers_stats(watch_dir, cur.strftime("%Y-%m-%d"))
    qa_questions = _read_pending_questions(watch_dir, answered_ids, cur, max_items=6)
    taste_line = _build_taste_line(watch_dir, places)

    dream_hm = parsed_log["last_dream_hm"] or trail_dream_hm
    status_pill = f"{dream_hm} 已整理记忆" if dream_hm else f"相识第 {days_together} 天"

    patrol_rounds = int(parsed_log["patrol_rounds"])
    if parsed_log["captured"] > 0:
        rounds_disp = max(1, patrol_rounds)
        patrol_line = f"今日巡守 {rounds_disp} 轮 · 挡掉 {parsed_log['quiet_pct']}% 噪音"
        funnel_note = f"帮你把 {parsed_log['quiet_pct']}% 噪音安静挡在门外~"
    else:
        patrol_line = f"哨兵轻声值守中 · 相识第 {days_together} 天"
        funnel_note = "今天风平浪静，哨兵正在轻声值守~"

    dream_note = (
        f"今晨 {dream_hm} 已复盘沉淀新记忆"
        if dream_hm
        else f"已记住 {rules_total} 条默契 · 印证 {qa_total} 个细节"
    )
    if not trail_items:
        trail_items = [f"后台足迹：{dream_note}"]

    return {
        "schema_version": 3,
        "server_ts": now_ts,
        "log_day": log_day,
        "qa": {
            "pending_count": len(qa_questions),
            "answered_today": qa_today,
            "answered_total": qa_total,
            "questions": qa_questions,
        },
        "funnel": {
            "captured": parsed_log["captured"],
            "silenced": parsed_log["silenced"],
            "inbox": parsed_log["inbox"],
            "nudged": parsed_log["nudged"],
            "sources_count": parsed_log["sources_count"],
            "patrol_rounds": patrol_rounds,
            "quiet_pct": parsed_log["quiet_pct"],
            "last_patrol_hm": parsed_log["last_patrol_hm"],
            "note": funnel_note,
        },
        "decisions": parsed_log["decisions"][:3],
        "memory": {
            "days_together": days_together,
            "status_pill": status_pill,
            "rules_count": rules_total,
            "wake_rules": wake_rules,
            "care_rules": care_rules,
            "cases_count": cases_total,
            "places_count": len(places),
            "reviews_total": reviews_total,
            "qa_answered_total": qa_total,
            "taste_line": taste_line,
            "dream_note": _clip_display(dream_note, 38),
            "patrol_line": patrol_line,
            "trail_items": trail_items,
            "watching_items": watching_items,
            "milestones": milestones,
        },
    }
