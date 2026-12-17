#!/usr/bin/env python3
"""Akashic Wrist 赛博共生体 · 实时生活同频与星砂养成引擎（Project Symbiote Phase 1）。

边界约束：
- 对 `watch/`（`events/`、`places.md`、`journal/`、`trail.md`、`notes.md`、`wrist-reviews.jsonl`）与 `mi_health.sqlite3`、
  `wrist_pad_state.json` 严格只读；
- 唯一写入对象为 `plugin-data/wrist-local/wrist_world_state.json`（`0600`，`asyncio.Lock` 串行化 + tmp `fsync` + `os.replace` 原子写）；
- 严守 HLT-001：体征陈旧（`status != "fresh"`）时绝不伪造久坐雾气或实时数值；
- 零 LLM 同步阻塞，单次 `/world` 构建 `< 25 ms`、载荷 `< 2.0 KiB`。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import time
from typing import Any
import weakref

from wrist_brief_service import (
    CST,
    DEFAULT_WATCH_DIR,
    _atomic_write_json,
    _clean_md_line,
    _clip_display,
    _load_json_readonly,
    _short_source_label,
    now_cst,
    read_mi_health_vitals,
)
from wrist_diag_service import load_tuning_overrides
from wrist_lyrics_engine import get_synced_lyrics_window

logger = logging.getLogger("wrist_world_engine")

_WORLD_STATE_IO_LOCK = threading.Lock()
_WORLD_STATE_LOOP_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()


def _world_state_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _WORLD_STATE_LOOP_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _WORLD_STATE_LOOP_LOCKS[loop] = lock
    return lock

DEFAULT_PHONE_USE_DB = Path("/home/namei/.akashic/workspace/plugin-data/phone-use-release/events.sqlite3")

MUSIC_APP_KEYWORDS = (
    "apple music",
    "网易云",
    "qq音乐",
    "spotify",
    "酷狗",
    "汽水音乐",
    "酷我",
    "music",
    "com.apple.android.music",
    "com.netease.cloudmusic",
    "com.tencent.qqmusic",
    "com.spotify.music",
    "com.kugou.android",
    "com.luna.music",
    "cn.kuwo.player",
    "com.miui.player",
)
VIDEO_APP_KEYWORDS = (
    "哔哩哔哩",
    "bilibili",
    "抖音",
    "youtube",
    "小红书",
    "tv.danmaku.bili",
    "com.ss.android.ugc.aweme",
    "com.google.android.youtube",
    "com.xingin.xhs",
)

MUSIC_STALE_SECONDS = 30 * 60
VIDEO_STALE_SECONDS = 12 * 60
DELIVERY_ACTIVE_SECONDS = 35 * 60
FOCUS_ACTIVE_SECONDS = 25 * 60
WAKE_CLEAR_SECONDS = 45 * 60
WAKE_REWARD_COOLDOWN_SECONDS = 30 * 60
ORB_TTL_SECONDS = 24 * 3600
COLLECTED_RETENTION_SECONDS = 7 * 24 * 3600

BOND_TIERS: tuple[tuple[int, int, str], ...] = (
    (1, 0, "星尘初遇"),
    (2, 100, "微光同行"),
    (3, 260, "星海搭档"),
    (4, 480, "共振频率"),
    (5, 760, "守夜星灵"),
    (6, 1110, "默契共生"),
    (7, 1460, "灵魂同频"),
    (8, 1810, "星河相守"),
)

BADGE_META: dict[str, str] = {
    "first_snow": "初雪同行",
    "night_owl": "深夜守望",
    "craft_streak": "星砂工匠",
    "fog_breaker": "破雾达人",
    "well_rested": "好梦满电",
    "music_lover": "耳机同频",
}

TOTAL_BADGES = 12


def _default_world_state() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "stardust_total": 0,
        "collected_event_ids": {},
        "last_motion_wake_ts": 0,
        "last_wake_reward_ts": 0,
        "rest_collect_count": 0,
        "unlocked_badges": [],
        "daily_stats": {},
    }


def _load_world_state_safe(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return _default_world_state()
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("world state root is not dict")
        base = _default_world_state()
        base.update(raw)
        if not isinstance(base.get("collected_event_ids"), dict):
            base["collected_event_ids"] = {}
        if not isinstance(base.get("unlocked_badges"), list):
            base["unlocked_badges"] = []
        if not isinstance(base.get("daily_stats"), dict):
            base["daily_stats"] = {}
        return base
    except Exception as exc:
        logger.warning("wrist_world_state corrupt, backing up and resetting: %s", exc)
        try:
            backup = state_path.with_name(f"{state_path.name}.corrupt.{int(time.time())}")
            shutil.copy2(state_path, backup)
        except Exception:
            pass
        return _default_world_state()


def _save_world_state_atomic(state_path: Path, state: dict[str, Any], now_ts: int) -> None:
    # Prune collected_event_ids older than 7 days to keep file compact
    cutoff = now_ts - COLLECTED_RETENTION_SECONDS
    collected = state.get("collected_event_ids")
    if isinstance(collected, dict):
        state["collected_event_ids"] = {
            str(k): int(v) for k, v in collected.items() if isinstance(v, (int, float)) and int(v) >= cutoff
        }
    # Retain recent 14 days of daily_stats
    daily = state.get("daily_stats")
    if isinstance(daily, dict) and len(daily) > 14:
        for k in sorted(daily.keys())[:-14]:
            daily.pop(k, None)
    _atomic_write_json(state_path, state)


def _compute_bond(stardust: int) -> tuple[int, str, int, int]:
    pts = max(0, int(stardust))
    level, cur_floor, title = BOND_TIERS[0][0], BOND_TIERS[0][1], BOND_TIERS[0][2]
    next_target = BOND_TIERS[1][1]
    for idx, (lv, floor, name) in enumerate(BOND_TIERS):
        if pts >= floor:
            level, cur_floor, title = lv, floor, name
            if idx + 1 < len(BOND_TIERS):
                next_target = BOND_TIERS[idx + 1][1]
            else:
                extra = (pts - floor) // 350
                level = lv + extra
                cur_floor = floor + extra * 350
                next_target = cur_floor + 350
    return level, title, cur_floor, next_target


def _parse_iso_ts(at_str: str) -> int | None:
    if not at_str:
        return None
    try:
        dt = datetime.fromisoformat(at_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=CST)
        return int(dt.timestamp())
    except Exception:
        return None


def _read_recent_events(watch_dir: Path, cur: datetime) -> list[dict[str, Any]]:
    """按时间正序读取昨日+今日 watch/events/*.jsonl（逐行容错跳过坏行）。"""
    events_dir = watch_dir / "events"
    yest_str = (cur - timedelta(days=1)).strftime("%Y-%m-%d")
    today_str = cur.strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    for day_str in (yest_str, today_str):
        fpath = events_dir / f"{day_str}.jsonl"
        if not fpath.exists():
            continue
        try:
            for raw in fpath.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if isinstance(obj, dict):
                    obj["_day"] = day_str
                    obj["_ts"] = _parse_iso_ts(str(obj.get("at") or ""))
                    out.append(obj)
        except OSError:
            continue
    return out


def _compute_days_together(watch_dir: Path, cur: datetime) -> int:
    journal_dir = watch_dir / "journal"
    earliest: datetime | None = None
    if journal_dir.exists():
        for f in journal_dir.glob("20??-??-??.md"):
            try:
                d = datetime.strptime(f.stem, "%Y-%m-%d").replace(tzinfo=CST)
                if earliest is None or d < earliest:
                    earliest = d
            except ValueError:
                continue
    if earliest is None:
        return 1
    delta = (cur.date() - earliest.date()).days
    return max(1, delta + 1)


def _read_places_list(watch_dir: Path) -> list[str]:
    places_path = watch_dir / "places.md"
    if not places_path.exists():
        return []
    names: list[str] = []
    try:
        for raw in places_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("- ") and ":" in line:
                name = line[2:].split(":", 1)[0].strip()
                if name and name not in names:
                    names.append(name)
    except OSError:
        pass
    return names


def _extract_latest_place(events: list[dict[str, Any]]) -> str:
    for item in reversed(events):
        if item.get("source") != "phone.location":
            continue
        text = str(item.get("text") or "")
        m = re.search(r"【([^】]{1,12})】", text)
        if m:
            return m.group(1).strip()
    return ""


def _resolve_day_phase(cur: datetime) -> str:
    mins = cur.hour * 60 + cur.minute
    if 330 <= mins < 510:  # 05:30 - 08:29
        return "dawn"
    if 510 <= mins < 1050:  # 08:30 - 17:29
        return "day"
    if 1050 <= mins < 1200:  # 17:30 - 19:59
        return "dusk"
    return "night"


def _parse_environment(events: list[dict[str, Any]], place: str, cur: datetime) -> dict[str, Any]:
    day_phase = _resolve_day_phase(cur)
    latest_amb: dict[str, Any] | None = None
    for item in reversed(events):
        if item.get("source") == "ambient-today":
            latest_amb = item
            break

    weather_fx = "stars"
    weather_word = "星夜" if day_phase == "night" else "晴朗"
    temp_c: float | None = None
    precip_prob: int | None = None
    weather_line = "等待今日天气同步"

    if latest_amb is not None:
        title = _clean_md_line(str(latest_amb.get("title") or ""))
        text = _clean_md_line(str(latest_amb.get("text") or ""))
        merged = f"{title} {text}"

        # Extract live temperature preferentially from "实时 XX 1.0°C"
        has_live_word = False
        m_live = re.search(r"实时\s*([^\d\-°C\s；;，,]{1,6})?\s*(-?\d+(?:\.\d+)?)°C", text)
        if m_live:
            if m_live.group(1):
                weather_word = m_live.group(1).strip()
                has_live_word = True
            try:
                temp_c = float(m_live.group(2))
            except ValueError:
                pass
        if temp_c is None:
            m_range = re.search(r"(-?\d+(?:\.\d+)?)°C", merged)
            if m_range:
                try:
                    temp_c = float(m_range.group(1))
                except ValueError:
                    pass

        m_prob = re.search(r"降水概率\s*(\d+)%", text)
        if m_prob:
            try:
                precip_prob = int(m_prob.group(1))
            except ValueError:
                pass

        # Determine weather_fx from live/today text (exclude "明日..." forecast tail)
        live_clause = text.split("；", 1)[0].split(";", 1)[0]
        fx_source = live_clause if has_live_word else f"{title} {text.split('明日', 1)[0]}"
        if any(k in fx_source for k in ("暴雪", "大雪", "中雪", "小雪", "雨夹雪", "雪")):
            weather_fx = "snow"
            if not has_live_word and weather_word in ("星夜", "晴朗"):
                weather_word = "小雪"
        elif any(k in fx_source for k in ("雷阵雨", "暴雨", "大雨", "中雨", "小雨", "阵雨", "雨")) and "无雨" not in fx_source:
            weather_fx = "rain"
            if not has_live_word and weather_word in ("星夜", "晴朗"):
                weather_word = "小雨"
        elif any(k in fx_source for k in ("雾", "霾")):
            weather_fx = "cloudy"
            if not has_live_word:
                weather_word = "微雾"
        elif "晴" in fx_source and day_phase in ("dawn", "day", "dusk"):
            weather_fx = "sun"
            if not has_live_word:
                weather_word = "晴"
        elif any(k in fx_source for k in ("阴", "多云")):
            weather_fx = "stars" if day_phase == "night" else "cloudy"
            if not has_live_word and weather_word in ("星夜", "晴朗"):
                weather_word = "多云"

        short_title = title.split("｜", 1)[0].split("|", 1)[0].strip()
        weather_line = _clip_display(short_title or f"{weather_word} {temp_c}°C", 36)

    short_place = place.replace("安大", "") if len(place) >= 4 else place
    temp_str = f"{int(round(temp_c))}°C" if temp_c is not None else ""
    w_tag = f"{weather_word}{(' ' + temp_str) if temp_str else ''}".strip()
    if short_place and w_tag:
        badge = _clip_display(f"{short_place} · {w_tag}", 22, ellipsis="")
    elif w_tag:
        badge = _clip_display(w_tag, 18, ellipsis="")
    else:
        badge = short_place or "星海模式"

    if weather_fx == "snow":
        bg_key = "bg_idle"
    elif weather_fx == "rain":
        bg_key = "bg_night"
    elif weather_fx == "sun":
        bg_key = "bg_warm"
    elif day_phase == "night":
        bg_key = "bg_night"
    else:
        bg_key = "bg_idle"

    return {
        "place": place,
        "weather_fx": weather_fx,
        "weather_word": weather_word,
        "temp_c": temp_c,
        "precip_prob": precip_prob,
        "day_phase": day_phase,
        "badge": badge,
        "bg_key": bg_key,
        "weather_line": weather_line,
    }


def _looks_like_pkg(s: str) -> bool:
    t = s.strip()
    return bool(t) and ("." in t) and (" " not in t) and all(ord(c) < 128 for c in t)


def _read_phone_use_media_events(phone_use_db: Path | None, cur: datetime) -> list[dict[str, Any]]:
    """严格只读查询 phone-use SQLite 最近 2 小时媒体事件与 device_state，避免等待 watch 周期巡检。"""
    if phone_use_db is None or not phone_use_db.exists():
        return []
    now_ts = int(cur.timestamp())
    cutoff_ms = (now_ts - 7200) * 1000
    out: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, str, str, str]] = set()
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"file:{phone_use_db}?mode=ro", uri=True, timeout=1.0)
        rows = list(
            conn.execute(
                "SELECT ts_ms, package_name, title, summary, payload_json "
                "FROM events WHERE adapter = 'media' AND ts_ms >= ? ORDER BY ts_ms ASC",
                (cutoff_ms,),
            )
        )
        state_rows = list(
            conn.execute(
                "SELECT ts_ms, package_name, title, summary, payload_json "
                "FROM device_state WHERE slot = 'media' AND ts_ms >= ? ORDER BY ts_ms ASC",
                (cutoff_ms,),
            )
        )
        for ts_ms, pkg, title, summary, payload_raw in rows + state_rows:
            if not isinstance(ts_ms, (int, float)):
                continue
            ts_s = int(ts_ms // 1000)
            pkg_s = str(pkg or "").strip()
            title_s = str(title or "").strip()
            sum_s = str(summary or "").strip()
            payload: dict[str, Any] = {}
            if payload_raw:
                try:
                    parsed = json.loads(str(payload_raw))
                    if isinstance(parsed, dict):
                        payload = parsed
                except Exception:
                    pass
            st_p = str(payload.get("state") or "").strip().lower()
            track_p = str(payload.get("title") or "").strip()
            artist_p = str(payload.get("artist") or "").strip()
            if not title_s and pkg_s and st_p:
                title_s = f"{pkg_s} [{st_p}] {track_p}".strip()
            if not sum_s and (track_p or artist_p):
                sum_s = f"{track_p} · {artist_p}" if (track_p and artist_p) else (track_p or artist_p)
            dedup = (ts_s, pkg_s, st_p or title_s, track_p)
            if dedup in seen_keys:
                continue
            seen_keys.add(dedup)
            dt_iso = datetime.fromtimestamp(ts_s, CST).isoformat()
            out.append(
                {
                    "at": dt_iso,
                    "source": "phone.media",
                    "package_name": pkg_s,
                    "title": title_s,
                    "text": sum_s,
                    "_payload_state": st_p,
                    "_payload_track": track_p,
                    "_payload_artist": artist_p,
                    "_day": dt_iso[:10],
                    "_ts": ts_s,
                    "_ts_ms": int(ts_ms),
                }
            )
    except Exception as exc:
        logger.debug("readonly phone-use media query skipped: %s", exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return out


def _parse_media_state(events: list[dict[str, Any]], now_ts: int) -> dict[str, Any] | None:
    """按 App 跟踪最新媒体播放状态，妥善合并包名壳事件与真实曲名事件。"""
    app_state: dict[str, dict[str, Any]] = {}
    pat = re.compile(r"^(.+?)\s*\[(playing|paused|stopped)\]\s*(.*)$", re.IGNORECASE)
    media_events = [e for e in events if e.get("source") == "phone.media" and isinstance(e.get("_ts"), int)]
    media_events.sort(key=lambda x: int(x.get("_ts") or 0))
    for item in media_events:
        ts = int(item["_ts"])
        title = _clean_md_line(str(item.get("title") or ""))
        text = _clean_md_line(str(item.get("text") or ""))
        pkg = str(item.get("package_name") or "").strip()
        m = pat.match(title)
        if m:
            app = m.group(1).strip()
            st = m.group(2).lower()
            rest_title = m.group(3).strip()
        elif item.get("_payload_state") and pkg:
            app = pkg
            st = str(item.get("_payload_state") or "").lower()
            rest_title = str(item.get("_payload_track") or "").strip()
        else:
            continue
        prev = app_state.get(app) or {}

        track = str(item.get("_payload_track") or "").strip()
        artist = str(item.get("_payload_artist") or "").strip()
        if not track and text and not _looks_like_pkg(text):
            if " · " in text:
                p1, p2 = text.split(" · ", 1)
                track, artist = p1.strip(), p2.strip()
            else:
                track = text
        elif not track and rest_title:
            track = rest_title
        elif not track and prev.get("track") and (ts - int(prev.get("ts") or 0)) <= 45:
            # Inherit track from adjacent non-shell event for the same app
            track = str(prev.get("track") or "")
            artist = str(prev.get("artist") or "")

        ts_ms = int(item.get("_ts_ms") or (ts * 1000))
        prev_ts_ms = int(prev.get("ts_ms") or 0)
        prev_track = str(prev.get("track") or "")
        prev_st = str(prev.get("state") or "")
        prev_accum = int(prev.get("accum_ms") or 0)
        prev_play_ms = int(prev.get("playing_since_ms") or 0)
        gap_ms = ts_ms - prev_ts_ms if prev_ts_ms > 0 else 0
        # 同一首歌若间隔超过 60s 再播放，视为重听（归零进度，避免累加旧播放时长）
        same_track = bool(track and prev_track and track == prev_track and 0 <= gap_ms <= 60_000 and prev_accum < 240_000)

        if not same_track:
            accum_ms = 0
            playing_since_ms = ts_ms if st == "playing" else 0
        else:
            if st == "playing":
                if prev_st == "playing" and prev_play_ms > 0:
                    accum_ms = prev_accum
                    playing_since_ms = prev_play_ms
                else:
                    accum_ms = prev_accum
                    playing_since_ms = ts_ms
            else:
                if prev_st == "playing" and prev_play_ms > 0:
                    accum_ms = prev_accum + max(0, min(240_000, ts_ms - prev_play_ms))
                else:
                    accum_ms = prev_accum
                playing_since_ms = 0

        app_state[app] = {
            "app": app,
            "pkg": pkg or str(prev.get("pkg") or ""),
            "state": st,
            "track": track,
            "artist": artist,
            "ts": ts,
            "ts_ms": ts_ms,
            "accum_ms": accum_ms,
            "playing_since_ms": playing_since_ms,
            "hm": str(item.get("at") or "")[11:16],
        }

    # Prefer active music app first, then active video app
    active_music: dict[str, Any] | None = None
    active_video: dict[str, Any] | None = None
    for app, info in app_state.items():
        if info.get("state") != "playing":
            continue
        age = now_ts - int(info.get("ts") or 0)
        low = f"{app} {info.get('pkg', '')}".lower()
        if any(k in low for k in MUSIC_APP_KEYWORDS):
            if 0 <= age <= MUSIC_STALE_SECONDS:
                if active_music is None or info["ts"] > active_music["ts"]:
                    active_music = {**info, "kind": "music"}
        elif any(k in low for k in VIDEO_APP_KEYWORDS):
            if 0 <= age <= VIDEO_STALE_SECONDS:
                if active_video is None or info["ts"] > active_video["ts"]:
                    active_video = {**info, "kind": "watching"}

    return active_music or active_video


def _detect_active_delivery(events: list[dict[str, Any]], now_ts: int) -> dict[str, Any] | None:
    latest: dict[str, Any] | None = None
    for item in reversed(events):
        if item.get("source") != "phone.delivery":
            continue
        ts = item.get("_ts")
        if not isinstance(ts, int) or (now_ts - ts) > DELIVERY_ACTIVE_SECONDS:
            break
        latest = item
        break
    if not latest:
        return None
    merged = _clean_md_line(f"{latest.get('title', '')} {latest.get('text', '')}")
    if any(k in merged for k in ("已送达", "指定位置", "取餐码", "已放入", "外卖柜", "已签收", "完成")):
        return None
    if any(k in merged for k in ("接单", "配送", "出餐", "骑手", "赶往", "取餐")):
        return {
            "hm": str(latest.get("at") or "")[11:16],
            "text": merged,
        }
    return None


def _detect_recent_focus(events: list[dict[str, Any]], now_ts: int) -> dict[str, Any] | None:
    for item in reversed(events):
        if item.get("source") != "local-workspace":
            continue
        ts = item.get("_ts")
        if not isinstance(ts, int) or (now_ts - ts) > FOCUS_ACTIVE_SECONDS:
            break
        title = _clean_md_line(str(item.get("title") or ""))
        if title:
            return {"title": title, "hm": str(item.get("at") or "")[11:16]}
    return None


def _build_live_activity(
    *,
    events: list[dict[str, Any]],
    vitals: dict[str, Any],
    env: dict[str, Any],
    last_wake_ts: int,
    cur: datetime,
) -> tuple[dict[str, Any], int]:
    """按严格优先级仲裁此刻实时生活同频状态，同时返回久坐雾度 `fog_level` (0..2)。"""
    now_ts = int(cur.timestamp())

    # Compute honest sedentary fog level (strictly HLT-001: never fog when stale)
    fog_level = 0
    sit = vitals.get("sit_minutes")
    recently_woken = last_wake_ts > 0 and (now_ts - last_wake_ts) < WAKE_CLEAR_SECONDS
    if vitals.get("status") == "fresh" and isinstance(sit, int) and not recently_woken:
        if sit >= 90:
            fog_level = 2
        elif sit >= 60:
            fog_level = 1

    # P1 & P2: Live media (Music > Video)
    media = _parse_media_state(events, now_ts)
    if media and media["kind"] == "music":
        raw_track = str(media.get("track") or "").strip()
        raw_artist = str(media.get("artist") or "").strip()
        track = _clip_display(raw_track, 18)
        artist = _clip_display(raw_artist, 12)
        if track and artist:
            whisper = f"陪你听《{track}》· {artist}"
            badge = _clip_display(f"{track} · {artist}", 18)
        elif track:
            whisper = f"陪你听《{track}》"
            badge = _clip_display(track, 18)
        else:
            whisper = "戴上耳机陪你一起听歌~"
            badge = "耳机同频"
        now_ms = int(cur.timestamp() * 1000)
        play_since_ms = int(media.get("playing_since_ms") or (int(media.get("ts") or now_ts) * 1000))
        accum_ms = int(media.get("accum_ms") or 0)
        elapsed_ms = max(0, accum_ms + max(0, now_ms - play_since_ms))
        return (
            {
                "mode": "music",
                "mood": "music",
                "motion": "sway",
                "fx": "music_notes",
                "badge": badge,
                "title": track or media["app"],
                "subtitle": artist or media["app"],
                "whisper": _clip_display(whisper, 36),
                "since_hm": media.get("hm") or "",
                "_raw_track": raw_track,
                "_raw_artist": raw_artist,
                "_elapsed_ms": elapsed_ms,
            },
            fog_level,
        )

    if media and media["kind"] == "watching":
        app_short = "B站" if "哔哩" in media["app"] else _clip_display(media["app"], 8, ellipsis="")
        track = _clip_display(media.get("track") or "", 20)
        whisper = f"陪你刷{app_short}呀，别看太晚咯~" if not track else f"在看「{track}」呀~"
        return (
            {
                "mode": "watching",
                "mood": "care",
                "motion": "soft",
                "fx": env["weather_fx"],
                "badge": f"陪看 {app_short}",
                "title": track or app_short,
                "subtitle": app_short,
                "whisper": _clip_display(whisper, 36),
                "since_hm": media.get("hm") or "",
            },
            fog_level,
        )

    # P3: Active food delivery on the way
    delivery = _detect_active_delivery(events, now_ts)
    if delivery:
        return (
            {
                "mode": "delivery",
                "mood": "hungry",
                "motion": "playful",
                "fx": env["weather_fx"],
                "badge": "盯外卖中",
                "title": "外卖在路上",
                "subtitle": "骑手配送中",
                "whisper": "外卖在路上啦，送到第一时间叫你~",
                "since_hm": delivery.get("hm") or "",
            },
            fog_level,
        )

    # P4: Recent Obsidian / code focus session
    focus = _detect_recent_focus(events, now_ts)
    if focus:
        short_focus = focus["title"].replace("Obsidian ", "").replace(" 笔记更新", "笔记")
        return (
            {
                "mode": "focus",
                "mood": "study",
                "motion": "soft",
                "fx": env["weather_fx"],
                "badge": "专注陪伴",
                "title": _clip_display(short_focus, 18),
                "subtitle": "本地工作区",
                "whisper": _clip_display(f"刚推进了{short_focus}，继续冲呀~", 36),
                "since_hm": focus.get("hm") or "",
            },
            fog_level,
        )

    # P5: Sedentary fog state
    if fog_level > 0 and isinstance(sit, int):
        whisper = (
            f"连坐{sit}分钟玻璃起雾啦，轻点两下擦雾叫醒我~"
            if fog_level >= 2
            else f"坐了{sit}分钟啦，起身伸个懒腰吧~"
        )
        return (
            {
                "mode": "sedentary_fog",
                "mood": "sleepy",
                "motion": "sleepy",
                "fx": env["weather_fx"],
                "badge": f"连坐 {sit}m",
                "title": "玻璃起雾啦",
                "subtitle": "轻点两下擦雾",
                "whisper": whisper,
                "since_hm": vitals.get("observed_hm") or "",
            },
            fog_level,
        )

    # P6: Ambient real-life world base (weather + place + time)
    temp_c = env.get("temp_c")
    precip = env.get("precip_prob") or 0
    wfx = env.get("weather_fx") or "stars"
    wword = env.get("weather_word") or ""
    if wfx == "snow" or (temp_c is not None and temp_c <= 4.0):
        t_txt = f"{int(round(temp_c))}°C" if temp_c is not None else "好冷"
        w_desc = "阴冷" if wword == "阴" else ("虽晴也" if wword == "晴" else (wword or "降温"))
        return (
            {
                "mode": "ambient_life",
                "mood": "cold",
                "motion": "shy",
                "fx": wfx,
                "badge": env["badge"],
                "title": wword or "雪天",
                "subtitle": env["place"] or "合肥",
                "whisper": f"外面{w_desc}才 {t_txt}，手别冻僵啦~",
                "since_hm": "",
            },
            0,
        )
    if wfx == "rain" and precip >= 60:
        return (
            {
                "mode": "ambient_life",
                "mood": "care",
                "motion": "soft",
                "fx": "rain",
                "badge": env["badge"],
                "title": wword or "雨天",
                "subtitle": env["place"] or "合肥",
                "whisper": f"外面{wword or '有雨'}，出门记得带伞哦~",
                "since_hm": "",
            },
            0,
        )
    if env["day_phase"] == "night" and (cur.hour >= 23 or cur.hour < 6):
        return (
            {
                "mode": "ambient_life",
                "mood": "sleepy",
                "motion": "sleepy",
                "fx": wfx,
                "badge": env["badge"],
                "title": "夜深陪伴",
                "subtitle": env["place"] or "星夜",
                "whisper": "夜深啦，别熬太晚，我陪着你呢~",
                "since_hm": "",
            },
            0,
        )

    return (
        {
            "mode": "ambient_life",
            "mood": "",
            "motion": "soft",
            "fx": wfx,
            "badge": env["badge"],
            "title": wword or "星海",
            "subtitle": env["place"] or "",
            "whisper": "",
            "since_hm": "",
        },
        0,
    )


def _classify_event_as_orb(item: dict[str, Any]) -> dict[str, Any] | None:
    """将真实人生里程碑事件映射为星砂掉落物（过滤高频噪音）。"""
    src = str(item.get("source") or "").strip()
    eid = str(item.get("id") or "").strip()
    if not src or not eid:
        return None
    title = _clean_md_line(str(item.get("title") or ""))
    text = _clean_md_line(str(item.get("text") or ""))
    merged = f"{title} {text}"

    if src == "local-workspace":
        short_t = title.replace("Obsidian ", "").replace(" 笔记更新", "笔记")
        return {
            "id": eid[:24],
            "source_key": src,
            "kind": "craft",
            "reward": 15,
            "label": "笔记",
            "pop_text": _clip_display(f"刚推进了{short_t or '工作区'}！专注 +15★", 36),
        }

    if src == "mi_health.sleep":
        m_h = re.search(r"(\d+)小时(\d+)分", title)
        mins = (int(m_h.group(1)) * 60 + int(m_h.group(2))) if m_h else 0
        if mins >= 420:
            return {
                "id": eid[:24],
                "source_key": src,
                "kind": "rest",
                "reward": 20,
                "label": "好梦",
                "pop_text": f"昨晚睡足 {m_h.group(1)}h{m_h.group(2)}m，满电 +20★",
            }
        return None

    if src == "mi_health.posture" and "已起身活动" in title:
        return {
            "id": eid[:24],
            "source_key": src,
            "kind": "vital",
            "reward": 15,
            "label": "元气",
            "pop_text": "起身活动回血成功！元气 +15★",
        }

    if src == "phone.job":
        if any(
            spam in merged
            for spam in (
                "推荐",
                "看过你",
                "谁看了",
                "热招",
                "新职位",
                "活跃",
                "量身",
                "一网打尽",
                "超适合",
                "精选",
                "为您",
                "速递",
                "急聘",
                "双选会",
                "礼包",
                "曝光",
                "周报",
            )
        ):
            return None
        return {
            "id": eid[:24],
            "source_key": src,
            "kind": "spark",
            "reward": 25,
            "label": "机遇",
            "pop_text": "收到求职新进展，快回手机看看 +25★",
        }

    if src in ("phone.delivery", "phone.shopping"):
        if any(k in merged for k in ("已送达", "指定位置", "取餐码", "取件码", "入柜", "签收")):
            return {
                "id": eid[:24],
                "source_key": src,
                "kind": "parcel",
                "reward": 10,
                "label": "补给",
                "pop_text": "补给送达啦，能量满满 +10★",
            }
        return None

    if any(k in src for k in ("OpenAI", "codex-releases", "英雄联盟", "Apex")):
        short_s = _short_source_label(src)
        return {
            "id": eid[:24],
            "source_key": "lore_news",
            "kind": "lore",
            "reward": 10,
            "label": "奇闻",
            "pop_text": _clip_display(f"捕获 {short_s} 新动态 +10★", 36),
        }

    return None


_LOG_SILENCED_ID_RE = re.compile(r"^-\s+\d{2}:\d{2}\s+#([a-zA-Z0-9_-]+)\s+\[[^\]]+\].*→\s*log\b")


def _read_silenced_event_ids(watch_dir: Path, cur: datetime) -> set[str]:
    """只读读取今日与昨日 watch/log 中已被值班判为 `→ log`（噪音）的事件 ID，防止营销推送冒充机遇星砂。"""
    silenced: set[str] = set()
    log_dir = watch_dir / "log"
    for offset in (0, 1):
        day_str = (cur - timedelta(days=offset)).strftime("%Y-%m-%d")
        p = log_dir / f"{day_str}.md"
        if not p.is_file():
            continue
        try:
            for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
                m = _LOG_SILENCED_ID_RE.match(raw.strip())
                if m:
                    silenced.add(m.group(1))
        except OSError:
            continue
    return silenced


def _extract_orbs(
    events: list[dict[str, Any]],
    state: dict[str, Any],
    cur: datetime,
    *,
    silenced_ids: set[str] | None = None,
    max_orbs: int = 3,
) -> list[dict[str, Any]]:
    now_ts = int(cur.timestamp())
    collected = state.get("collected_event_ids") or {}
    muted = silenced_ids or set()
    per_source_count: dict[str, int] = {}
    orbs: list[dict[str, Any]] = []

    for item in reversed(events):
        if len(orbs) >= max_orbs:
            break
        ts = item.get("_ts")
        if isinstance(ts, int) and (now_ts - ts) > ORB_TTL_SECONDS:
            continue
        eid = str(item.get("id") or "").strip()
        if not eid or eid in collected:
            continue
        orb = _classify_event_as_orb(item)
        if not orb:
            continue
        if orb["kind"] in ("spark", "lore") and eid in muted:
            continue
        skey = orb["source_key"]
        cap = 1 if skey == "lore_news" else 3
        if per_source_count.get(skey, 0) >= cap:
            continue
        per_source_count[skey] = per_source_count.get(skey, 0) + 1
        orbs.append(
            {
                "id": orb["id"],
                "kind": orb["kind"],
                "slot": len(orbs),
                "reward": orb["reward"],
                "label": orb["label"],
                "pop_text": orb["pop_text"],
            }
        )
    return orbs


def _maybe_unlock_passive_badges(
    state: dict[str, Any],
    env: dict[str, Any],
    activity: dict[str, Any],
    cur: datetime,
) -> bool:
    unlocked = list(state.get("unlocked_badges") or [])
    changed = False

    def add_badge(bid: str) -> None:
        nonlocal changed
        if bid not in unlocked:
            unlocked.append(bid)
            changed = True

    if env.get("weather_fx") == "snow":
        add_badge("first_snow")
    if (cur.hour == 0 and cur.minute >= 30) or (1 <= cur.hour < 4):
        add_badge("night_owl")
    if activity.get("mode") == "music":
        add_badge("music_lover")

    if changed:
        state["unlocked_badges"] = unlocked
    return changed


def _unlock_passive_badges_atomic(state_path: Path, badge_ids: list[str], now_ts: int) -> list[str]:
    """在线程锁内重载最新状态并仅合并新增被动徽章，防止覆盖并发星砂或星砂球收集记录。"""
    with _WORLD_STATE_IO_LOCK:
        latest = _load_world_state_safe(state_path)
        unlocked = list(latest.get("unlocked_badges") or [])
        changed = False
        for bid in badge_ids:
            if bid not in unlocked:
                unlocked.append(bid)
                changed = True
        if changed:
            latest["unlocked_badges"] = unlocked
            _save_world_state_atomic(state_path, latest, now_ts)
        return unlocked


def _supports_v015_sprites(client_version: str) -> bool:
    """未传版本号（测试/新端）默认启用 v0.15 立绘；旧版端侧（< 0.15.0）平滑映射回既有立绘防退化。"""
    v = (client_version or "").strip().lstrip("vV")
    if not v:
        return True
    parts = re.findall(r"\d+", v)
    if len(parts) < 2:
        return True
    major = int(parts[0])
    minor = int(parts[1])
    patch = int(parts[2]) if len(parts) >= 3 else 0
    return (major, minor, patch) >= (0, 15, 0)


def build_world_payload(
    *,
    watch_dir: Path,
    mi_health_db: Path,
    world_state_path: Path,
    phone_use_db: Path | None = None,
    client_version: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """构建 GET /world（< 2.0 KiB，零 LLM 同步阻塞）。"""
    cur = now or now_cst()
    now_ts = int(cur.timestamp())
    today_str = cur.strftime("%Y-%m-%d")

    state = _load_world_state_safe(world_state_path)
    events = _read_recent_events(watch_dir, cur)
    effective_phone_db = phone_use_db
    if effective_phone_db is None:
        try:
            if watch_dir.resolve() == DEFAULT_WATCH_DIR.resolve():
                effective_phone_db = DEFAULT_PHONE_USE_DB
        except OSError:
            pass
    live_media = _read_phone_use_media_events(effective_phone_db, cur)
    if live_media:
        events = events + live_media
    vitals = read_mi_health_vitals(mi_health_db, now_ts=now_ts)
    place = _extract_latest_place(events)
    places = _read_places_list(watch_dir)
    env = _parse_environment(events, place, cur)
    last_wake_ts = int(state.get("last_motion_wake_ts") or 0)
    activity, fog_level = _build_live_activity(
        events=events,
        vitals=vitals,
        env=env,
        last_wake_ts=last_wake_ts,
        cur=cur,
    )
    if not _supports_v015_sprites(client_version):
        legacy_map = {"study": "salute", "cold": "care"}
        cur_mood = str(activity.get("mood") or "")
        if cur_mood in legacy_map:
            activity["mood"] = legacy_map[cur_mood]
            if cur_mood == "cold":
                activity["motion"] = "soft"
    silenced_ids = _read_silenced_event_ids(watch_dir, cur)
    orbs = _extract_orbs(events, state, cur, silenced_ids=silenced_ids, max_orbs=3)

    prev_badges = set(state.get("unlocked_badges") or [])
    if _maybe_unlock_passive_badges(state, env, activity, cur):
        added_badges = [b for b in (state.get("unlocked_badges") or []) if b not in prev_badges]
        try:
            state["unlocked_badges"] = _unlock_passive_badges_atomic(world_state_path, added_badges, now_ts)
        except Exception:
            pass

    stardust_total = int(state.get("stardust_total") or 0)
    bond_level, bond_title, cur_floor, next_target = _compute_bond(stardust_total)
    days_together = _compute_days_together(watch_dir, cur)
    today_stats = (state.get("daily_stats") or {}).get(today_str) or {}
    craft_today = sum(
        1 for item in events if item.get("_day") == today_str and item.get("source") == "local-workspace"
    )
    collected_today = int(today_stats.get("collected") or 0)

    if craft_today > 0:
        craft_line = f"今日推进 {craft_today} 次笔记/代码 · 收 {collected_today} 颗星砂"
    else:
        craft_line = f"今日已收 {collected_today} 颗星砂 · 保持节奏"

    sleep_lbl = vitals.get("sleep_label") or "--"
    if vitals.get("status") == "fresh":
        st_val = vitals.get("steps")
        hr_val = vitals.get("hr_bpm")
        vital_line = f"心率 {hr_val if hr_val is not None else '--'} · {st_val if st_val is not None else '--'} 步 · 睡 {sleep_lbl}"
    else:
        vital_line = f"昨晚睡 {sleep_lbl} · 实时体征待同步"

    unlocked_ids = [b for b in (state.get("unlocked_badges") or []) if b in BADGE_META]
    badge_labels = [BADGE_META[b] for b in unlocked_ids[:4]]

    raw_track = str(activity.pop("_raw_track", "") or "")
    raw_artist = str(activity.pop("_raw_artist", "") or "")
    elapsed_ms = int(activity.pop("_elapsed_ms", 0) or 0)
    lyrics_block: dict[str, Any] | None = None
    if activity.get("mode") == "music" and raw_track:
        lyrics_block = get_synced_lyrics_window(
            raw_track,
            raw_artist,
            elapsed_ms,
            cache_dir=world_state_path.parent / "lyrics_cache",
            allow_network=True,
            wait_ms=850,
        )

    payload: dict[str, Any] = {
        "schema_version": 2,
        "server_ts": now_ts,
        "activity": activity,
        "environment": {
            "place": env["place"],
            "weather_fx": env["weather_fx"],
            "badge": env["badge"],
            "temp_c": env["temp_c"],
            "day_phase": env["day_phase"],
            "bg_key": env["bg_key"],
        },
        "vitality": {
            "status": vitals.get("status") or "unavailable",
            "fog_level": fog_level,
            "hr_bpm": vitals.get("hr_bpm"),
            "sit_minutes": vitals.get("sit_minutes"),
            "steps": vitals.get("steps"),
            "sleep_label": sleep_lbl,
            "observed_hm": vitals.get("observed_hm") or "--",
        },
        "orbs": orbs,
        "growth": {
            "days_together": days_together,
            "stardust_total": stardust_total,
            "bond_level": bond_level,
            "bond_title": bond_title,
            "level_floor": cur_floor,
            "next_level_stardust": next_target,
        },
        "journal": {
            "craft_line": _clip_display(craft_line, 40),
            "vital_line": _clip_display(vital_line, 40),
            "weather_line": _clip_display(env["weather_line"], 40),
            "places_count": len(places),
            "badges": badge_labels,
            "badges_unlocked": len(unlocked_ids),
            "badges_total": TOTAL_BADGES,
        },
    }
    if lyrics_block is not None:
        payload["lyrics"] = lyrics_block
    tuning = load_tuning_overrides(world_state_path.parent / "wrist_tuning.json", now_ts=now_ts)
    if tuning:
        payload["tuning"] = tuning
    return payload


def _collect_world_orb_sync(
    *,
    watch_dir: Path,
    world_state_path: Path,
    eid: str,
    cur: datetime,
) -> dict[str, Any]:
    now_ts = int(cur.timestamp())
    today_str = cur.strftime("%Y-%m-%d")
    with _WORLD_STATE_IO_LOCK:
        state = _load_world_state_safe(world_state_path)
        collected = state["collected_event_ids"]
        stardust_before = int(state.get("stardust_total") or 0)
        old_lv, _, _, _ = _compute_bond(stardust_before)

        if eid in collected:
            lv, title, _, nxt = _compute_bond(stardust_before)
            return {
                "ok": True,
                "duplicate": True,
                "event_id": eid,
                "reward": 0,
                "stardust_total": stardust_before,
                "bond_level": lv,
                "bond_title": title,
                "next_level_stardust": nxt,
                "level_up": False,
                "ack_line": "这颗星砂已经收进瓶子啦~",
            }

        # Look up matching event to determine authentic reward & pop text
        events = _read_recent_events(watch_dir, cur)
        matched_orb: dict[str, Any] | None = None
        for item in reversed(events):
            if str(item.get("id") or "").strip() == eid:
                matched_orb = _classify_event_as_orb(item)
                break

        reward = int(matched_orb["reward"]) if matched_orb else 10
        kind = str(matched_orb["kind"]) if matched_orb else "craft"
        ack_line = str(matched_orb["pop_text"]) if matched_orb else f"收下一颗星砂 +{reward}★"

        collected[eid] = now_ts
        state["stardust_total"] = stardust_before + reward
        day_bucket = state["daily_stats"].setdefault(today_str, {"craft": 0, "collected": 0, "wakes": 0, "reviews": 0})
        day_bucket["collected"] = int(day_bucket.get("collected") or 0) + 1
        if kind == "craft":
            day_bucket["craft"] = int(day_bucket.get("craft") or 0) + 1
            if day_bucket["craft"] >= 2 and "craft_streak" not in state["unlocked_badges"]:
                state["unlocked_badges"].append("craft_streak")
        if kind == "rest":
            state["rest_collect_count"] = int(state.get("rest_collect_count") or 0) + 1
            if state["rest_collect_count"] >= 3 and "well_rested" not in state["unlocked_badges"]:
                state["unlocked_badges"].append("well_rested")

        _save_world_state_atomic(world_state_path, state, now_ts)
        new_total = int(state["stardust_total"])
        new_lv, new_title, _, nxt = _compute_bond(new_total)
        level_up = new_lv > old_lv
        if level_up:
            ack_line = f"默契升级 Lv.{new_lv} {new_title}！"

        return {
            "ok": True,
            "duplicate": False,
            "event_id": eid,
            "reward": reward,
            "stardust_total": new_total,
            "bond_level": new_lv,
            "bond_title": new_title,
            "next_level_stardust": nxt,
            "level_up": level_up,
            "ack_line": ack_line,
        }


async def collect_world_orb(
    *,
    watch_dir: Path,
    world_state_path: Path,
    event_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """严格幂等地收集一枚人生星砂球。"""
    cur = now or now_cst()
    eid = str(event_id or "").strip()[:32]
    if not eid:
        return {"ok": False, "error": "missing_event_id", "ack_line": "无效的星砂编号"}

    async with _world_state_lock():
        return await asyncio.to_thread(
            _collect_world_orb_sync,
            watch_dir=watch_dir,
            world_state_path=world_state_path,
            eid=eid,
            cur=cur,
        )


def _record_world_wake_sync(
    *,
    world_state_path: Path,
    clean_method: str,
    cur: datetime,
) -> dict[str, Any]:
    now_ts = int(cur.timestamp())
    today_str = cur.strftime("%Y-%m-%d")
    with _WORLD_STATE_IO_LOCK:
        state = _load_world_state_safe(world_state_path)
        last_reward_ts = int(state.get("last_wake_reward_ts") or 0)
        reward = 10 if (now_ts - last_reward_ts) >= WAKE_REWARD_COOLDOWN_SECONDS else 0
        state["last_motion_wake_ts"] = now_ts
        if reward > 0:
            state["last_wake_reward_ts"] = now_ts
            state["stardust_total"] = int(state.get("stardust_total") or 0) + reward
        if clean_method == "shake" and "fog_breaker" not in state["unlocked_badges"]:
            state["unlocked_badges"].append("fog_breaker")

        day_bucket = state["daily_stats"].setdefault(today_str, {"craft": 0, "collected": 0, "wakes": 0, "reviews": 0})
        day_bucket["wakes"] = int(day_bucket.get("wakes") or 0) + 1
        _save_world_state_atomic(world_state_path, state, now_ts)

        total = int(state.get("stardust_total") or 0)
        lv, title, _, nxt = _compute_bond(total)
        ack = (
            f"呼哇——雾散啦满血复活 +{reward}★！"
            if reward > 0
            else "雾气擦干净啦，记得起身喝口水~"
        )
        return {
            "ok": True,
            "method": clean_method,
            "reward": reward,
            "fog_level": 0,
            "stardust_total": total,
            "bond_level": lv,
            "bond_title": title,
            "next_level_stardust": nxt,
            "ack_line": ack,
        }


async def record_world_wake(
    *,
    world_state_path: Path,
    method: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """记录体感甩腕 / 擦雾唤醒：清雾 45 分钟，满足 30 分钟冷却则奖励 +10 星砂。"""
    cur = now or now_cst()
    clean_method = "shake" if str(method or "").strip().lower() == "shake" else "rub_tap"

    async with _world_state_lock():
        return await asyncio.to_thread(
            _record_world_wake_sync,
            world_state_path=world_state_path,
            clean_method=clean_method,
            cur=cur,
        )


def _award_review_stardust_sync(
    *,
    world_state_path: Path,
    reward: int,
    cur: datetime,
) -> dict[str, Any]:
    now_ts = int(cur.timestamp())
    today_str = cur.strftime("%Y-%m-%d")
    with _WORLD_STATE_IO_LOCK:
        state = _load_world_state_safe(world_state_path)
        state["stardust_total"] = int(state.get("stardust_total") or 0) + max(0, int(reward))
        day_bucket = state["daily_stats"].setdefault(today_str, {"craft": 0, "collected": 0, "wakes": 0, "reviews": 0})
        day_bucket["reviews"] = int(day_bucket.get("reviews") or 0) + 1
        _save_world_state_atomic(world_state_path, state, now_ts)
        total = int(state["stardust_total"])
        lv, title, _, nxt = _compute_bond(total)
        return {
            "stardust_total": total,
            "bond_level": lv,
            "bond_title": title,
            "next_level_stardust": nxt,
        }


async def award_review_stardust(
    *,
    world_state_path: Path,
    reward: int = 5,
    now: datetime | None = None,
) -> dict[str, Any]:
    """第 2/3/4 屏问答或共学打分后联动增加星砂与今日次数。"""
    cur = now or now_cst()
    async with _world_state_lock():
        return await asyncio.to_thread(
            _award_review_stardust_sync,
            world_state_path=world_state_path,
            reward=reward,
            cur=cur,
        )
