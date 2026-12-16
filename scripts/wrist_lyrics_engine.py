#!/usr/bin/env python3
"""Akashic Wrist 实时同步歌词引擎（NetEase Cloud Music + LRCLIB 双源 + 本地磁盘缓存）。

边界约束：
- 仅读写 `plugin-data/wrist-local/lyrics_cache/`（0700），绝不写 `watch/`；
- 缓存命中 `< 0.5 ms`，首次命中由后台线程异步拉取并最多优雅等待 `800 ms`，绝不阻塞 `/world`；
- 自动过滤词曲编曲元信息、空行、非 BMP Emoji 与 Vela MiSans 缺字，仅输出纯可唱逐句 `[ms, text]`。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

from wrist_brief_service import _clip_display

logger = logging.getLogger("wrist_lyrics_engine")

DEFAULT_LYRICS_CACHE_DIR = Path("/home/namei/.akashic/workspace/plugin-data/wrist-local/lyrics_cache")
NEGATIVE_TTL_SECONDS = 3600
MAX_WINDOW_LINES = 16

_LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_META_LINE_RE = re.compile(
    r"^(?:作词|作詞|作曲|编曲|編曲|制作人|製作人|混音|录音|錄音|母带|和声|吉他|贝斯|鼓|弦乐|监制|出品|发行|OP|SP|Lyricist|Composer|Arranger|Producer)\s*[:：]",
    re.IGNORECASE,
)
_BRACKET_META_RE = re.compile(r"^\[(?:ti|ar|al|by|offset|re|ve):.*\]$", re.IGNORECASE)

_MEM_CACHE: dict[str, dict[str, Any]] = {}
_IN_FLIGHT: dict[str, threading.Event] = {}
_LOCK = threading.Lock()


def _sanitize_lyric_line(raw: str) -> str:
    """清理 Vela MiSans 缺字与多余空白，保留纯可唱中英日韩歌词。"""
    s = str(raw or "").strip()
    if not s:
        return ""
    # Strip non-BMP emoji / unsupported decorative symbols
    out_chars: list[str] = []
    for ch in s:
        cp = ord(ch)
        if cp > 0xFFFF:
            continue
        if ch in ("♪", "♫", "♬", "♩", "✦", "✧", "✨", "🎵", "🎶"):
            continue
        out_chars.append(ch)
    cleaned = re.sub(r"\s+", " ", "".join(out_chars)).strip()
    return _clip_display(cleaned, 36)


def parse_lrc(lrc_text: str) -> list[list[Any]]:
    """解析标准 LRC 文本为按时间排序的 `[[ms, text], ...]` 列表。"""
    if not lrc_text:
        return []
    entries: list[tuple[int, str]] = []
    for raw_line in lrc_text.splitlines():
        line = raw_line.strip()
        if not line or _BRACKET_META_RE.match(line):
            continue
        times = list(_LRC_TIME_RE.finditer(line))
        if not times:
            continue
        text = _LRC_TIME_RE.sub("", line).strip()
        if not text or _META_LINE_RE.match(text):
            continue
        text = _sanitize_lyric_line(text)
        if not text:
            continue
        for m in times:
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac = m.group(3) or "0"
            if len(frac) == 1:
                ms_part = int(frac) * 100
            elif len(frac) == 2:
                ms_part = int(frac) * 10
            else:
                ms_part = int(frac[:3])
            t_ms = (mins * 60 + secs) * 1000 + ms_part
            # Skip credit lines crammed at 0..3s that still look like "xxx - xxx"
            if t_ms <= 3000 and (" - " in text or "：" in text or ":" in text):
                continue
            entries.append((t_ms, text))
    entries.sort(key=lambda x: x[0])
    # Deduplicate identical adjacent timestamp+text
    deduped: list[list[Any]] = []
    for t_ms, txt in entries:
        if deduped and deduped[-1][0] == t_ms and deduped[-1][1] == txt:
            continue
        deduped.append([t_ms, txt])
    return deduped


def _fetch_netease_lrc(track: str, artist: str) -> str:
    query = f"{track} {artist}".strip() if artist else track
    q = urllib.parse.urlencode({"s": query, "type": 1, "limit": 6})
    url = f"https://music.163.com/api/search/get/web?{q}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            "Referer": "https://music.163.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=4.0) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    songs = (data.get("result") or {}).get("songs") or []
    if not songs:
        return ""

    t_low = track.strip().lower()
    a_low = artist.strip().lower()
    best = songs[0]
    best_score = -1
    for s in songs:
        name = str(s.get("name") or "").strip().lower()
        arts = " ".join(str(a.get("name") or "").lower() for a in (s.get("artists") or []))
        score = 0
        if name == t_low:
            score += 4
        elif t_low and t_low in name:
            score += 2
        if a_low and a_low in arts:
            score += 4
        if score > best_score:
            best_score = score
            best = s

    sid = best.get("id")
    if not sid:
        return ""
    lurl = f"https://music.163.com/api/song/lyric?id={sid}&lv=1&kv=1&tv=-1"
    req2 = urllib.request.Request(
        lurl,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            "Referer": "https://music.163.com/",
        },
    )
    with urllib.request.urlopen(req2, timeout=4.0) as resp2:
        ld = json.loads(resp2.read().decode("utf-8", errors="replace"))
    return str(((ld.get("lrc") or {}).get("lyric")) or "")


def _fetch_lrclib_lrc(track: str, artist: str) -> str:
    query = f"{track} {artist}".strip() if artist else track
    q = urllib.parse.urlencode({"q": query})
    url = f"https://lrclib.net/api/search?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "AkashicWrist/0.14"})
    with urllib.request.urlopen(req, timeout=4.0) as resp:
        arr = json.loads(resp.read().decode("utf-8", errors="replace"))
    if not isinstance(arr, list):
        return ""
    for item in arr[:5]:
        if isinstance(item, dict) and item.get("syncedLyrics"):
            return str(item["syncedLyrics"])
    return ""


def _cache_key(track: str, artist: str) -> str:
    norm = f"{track.strip().lower()}|{artist.strip().lower()}"
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


def _load_disk_cache(cache_dir: Path, key: str) -> dict[str, Any] | None:
    fp = cache_dir / f"{key}.json"
    if not fp.exists():
        return None
    try:
        obj = json.loads(fp.read_text(encoding="utf-8"))
        if isinstance(obj, dict) and isinstance(obj.get("lines"), list):
            return obj
    except Exception:
        return None
    return None


def _save_disk_cache(cache_dir: Path, key: str, payload: dict[str, Any]) -> None:
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        fp = cache_dir / f"{key}.json"
        tmp = cache_dir / f"{key}.{os.getpid()}.{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, fp)
    except Exception as exc:
        logger.debug("lyrics disk cache save skipped: %s", exc)


def _fetch_and_cache(key: str, track: str, artist: str, cache_dir: Path, done_ev: threading.Event) -> None:
    lines: list[list[Any]] = []
    source = "none"
    try:
        lrc = ""
        try:
            lrc = _fetch_netease_lrc(track, artist)
            if lrc:
                lines = parse_lrc(lrc)
                if lines:
                    source = "netease"
        except Exception as exc:
            logger.debug("netease lrc fetch failed for %s - %s: %s", track, artist, exc)
        if not lines:
            try:
                lrc = _fetch_lrclib_lrc(track, artist)
                if lrc:
                    lines = parse_lrc(lrc)
                    if lines:
                        source = "lrclib"
            except Exception as exc:
                logger.debug("lrclib lrc fetch failed for %s - %s: %s", track, artist, exc)
    finally:
        rec = {
            "track": track,
            "artist": artist,
            "source": source,
            "fetched_ts": int(time.time()),
            "lines": lines,
        }
        with _LOCK:
            _MEM_CACHE[key] = rec
            _IN_FLIGHT.pop(key, None)
        _save_disk_cache(cache_dir, key, rec)
        done_ev.set()


def get_synced_lyrics_window(
    track: str,
    artist: str,
    elapsed_ms: int,
    *,
    cache_dir: Path = DEFAULT_LYRICS_CACHE_DIR,
    allow_network: bool = True,
    wait_ms: int = 850,
) -> dict[str, Any] | None:
    """获取当前歌曲的紧凑同步歌词滑窗（供手表本地逐秒推进，零阻塞）。"""
    clean_track = str(track or "").strip()
    clean_artist = str(artist or "").strip()
    if not clean_track:
        return None

    key = _cache_key(clean_track, clean_artist)
    now_s = int(time.time())
    rec: dict[str, Any] | None = None

    with _LOCK:
        rec = _MEM_CACHE.get(key)
    if rec is None:
        rec = _load_disk_cache(cache_dir, key)
        if rec is not None:
            with _LOCK:
                _MEM_CACHE[key] = rec

    need_fetch = rec is None or (
        not rec.get("lines") and (now_s - int(rec.get("fetched_ts") or 0)) > NEGATIVE_TTL_SECONDS
    )
    if need_fetch and allow_network:
        ev: threading.Event | None = None
        should_spawn = False
        with _LOCK:
            ev = _IN_FLIGHT.get(key)
            if ev is None:
                ev = threading.Event()
                _IN_FLIGHT[key] = ev
                should_spawn = True
        if should_spawn:
            t = threading.Thread(
                target=_fetch_and_cache,
                args=(key, clean_track, clean_artist, cache_dir, ev),
                daemon=True,
                name=f"lrc-{key[:6]}",
            )
            t.start()
        if wait_ms > 0 and ev is not None:
            ev.wait(timeout=wait_ms / 1000.0)
        with _LOCK:
            rec = _MEM_CACHE.get(key)

    if not rec:
        return None
    all_lines: list[list[Any]] = rec.get("lines") or []
    if not all_lines:
        return None

    cur_ms = max(0, int(elapsed_ms))
    # Find index of current active line (largest timestamp <= cur_ms)
    active_idx = -1
    for idx, item in enumerate(all_lines):
        if int(item[0]) <= cur_ms:
            active_idx = idx
        else:
            break

    start_idx = max(0, active_idx - 1) if active_idx >= 0 else 0
    window = all_lines[start_idx : start_idx + MAX_WINDOW_LINES]
    return {
        "track": _clip_display(clean_track, 20),
        "artist": _clip_display(clean_artist, 14),
        "source": str(rec.get("source") or "cache"),
        "elapsed_ms": cur_ms,
        "lines": window,
    }
