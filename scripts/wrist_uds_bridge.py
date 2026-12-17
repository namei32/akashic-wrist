#!/usr/bin/env python3
"""轻量宿主转发器 + 赛博共生体 / 值班哨兵边缘网关：
- `/healthz`、`/pad`、`/sprite`、`/decide` 100% 原样透传至 `/home/namei/.akashic/workspace/runtime/wrist.sock`；
- `/world`、`/world/collect`、`/world/wake`、`/mind`、`/qa/answer` 以及兼容旧包的 `/brief*`、`/sentinel*` 严格校验 `wrist_token` Bearer 鉴权；
- 所有同步磁盘/SQLite/歌词读取均经 `asyncio.to_thread` 下沉至工作线程，避免阻塞事件循环影响并发拍板透传。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path
import signal
import sys
import urllib.parse

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from wrist_brief_service import (  # noqa: E402
    DEFAULT_TTS_BIN,
    DEFAULT_TTS_CACHE_DIR,
    DEFAULT_WATCH_DIR,
    _load_json_readonly,
    build_brief_payload,
    build_sentinel_payload,
    handle_brief_action,
    now_cst,
    record_sentinel_review,
    synthesize_brief_mp3,
    verify_bearer_token,
)
from wrist_diag_service import read_recent_telemetry, record_telemetry  # noqa: E402
from wrist_mind_engine import build_mind_payload, record_qa_answer  # noqa: E402
from wrist_world_engine import (  # noqa: E402
    award_review_stardust,
    build_world_payload,
    collect_world_orb,
    record_world_wake,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("wrist_uds_bridge")

LOCAL_BRIEF_PATHS = frozenset(
    {
        "/brief",
        "/brief/audio",
        "/brief/action",
        "/sentinel",
        "/sentinel/audio",
        "/sentinel/review",
        "/world",
        "/world/collect",
        "/world/wake",
        "/mind",
        "/qa/answer",
        "/debug/telemetry",
    }
)
MAX_HEADER_BYTES = 16384
MAX_BODY_BYTES = 32768


def _read_expected_token(token_path: Path) -> str:
    try:
        return token_path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _build_http_response(status: int, reason: str, content_type: str, body: bytes) -> bytes:
    head = (
        f"HTTP/1.1 {status} {reason}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    return head + body


def _json_response(status: int, reason: str, payload: dict[str, object]) -> bytes:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return _build_http_response(status, reason, "application/json; charset=utf-8", body)


DEFAULT_COMPANION_LINE = "在陪着你呀"


def _is_stale_meal_or_delivery_line(line: str, hour_cst: int) -> bool:
    """检测明显过时的餐点或一次性送达播报（在无活跃 expression / proposal 时不应跨时段滞留主屏）。"""
    if any(k in line for k in ("到啦", "已送达", "下楼取", "取餐", "取件")):
        return True
    if "早饭" in line or "早餐" in line or "早安" in line:
        return not (5 <= hour_cst < 11)
    if "午饭" in line or "午餐" in line:
        return not (10 <= hour_cst < 15)
    if "晚饭" in line or "晚餐" in line:
        return not (16 <= hour_cst < 22)
    if "夜宵" in line:
        return not (hour_cst >= 21 or hour_cst < 4)
    return False


def sanitize_pad_payload(
    pad_obj: dict[str, object],
    pad_state_path: Path,
    *,
    now_dt: object = None,
) -> dict[str, object]:
    """只读净化 GET /pad 中因 wrist_express 过期后未回收而跨天滞留的 companion_line（零侵入 akashic-core）。"""
    if pad_obj.get("expression") is not None:
        return pad_obj
    comp = str(pad_obj.get("companion_line") or "").strip()
    if not comp or comp == DEFAULT_COMPANION_LINE:
        return pad_obj

    cur = now_dt if hasattr(now_dt, "hour") else now_cst()
    now_ts = int(cur.timestamp())  # type: ignore[union-attr]
    hour_cst = int(cur.hour)  # type: ignore[union-attr]

    stale = _is_stale_meal_or_delivery_line(comp, hour_cst)
    if not stale:
        raw_state = _load_json_readonly(pad_state_path)
        raw_expr = raw_state.get("expression")
        if isinstance(raw_expr, dict):
            exp_ts = float(raw_expr.get("expires_ts") or 0)
            created_ts = float(raw_expr.get("created_ts") or 0)
            raw_txt = str(raw_expr.get("text") or "").strip()
            comp_stem = comp.rstrip("…. ~～。")
            if (0 < exp_ts <= now_ts) and (
                (comp_stem and raw_txt.startswith(comp_stem))
                or (created_ts > 0 and (now_ts - created_ts) > 5400)
            ):
                stale = True

    if stale:
        out = dict(pad_obj)
        out["companion_line"] = DEFAULT_COMPANION_LINE
        return out
    return pad_obj


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
        pass
    finally:
        try:
            if writer.can_write_eof():
                writer.write_eof()
        except Exception:
            pass


async def _handle_local_brief_request(
    *,
    method: str,
    path: str,
    query: str = "",
    headers: dict[str, str],
    body: bytes,
    token_path: Path,
    watch_dir: Path,
    mi_health_db: Path,
    pad_state_path: Path,
    actions_path: Path,
    world_state_path: Path,
    ntfy_cfg_path: Path,
    wrist_cfg_path: Path,
    tts_bin: Path,
    tts_cache_dir: Path,
) -> bytes:
    expected = await asyncio.to_thread(_read_expected_token, token_path)
    if not verify_bearer_token(headers.get("authorization"), expected):
        return _json_response(401, "Unauthorized", {"ok": False, "error": "unauthorized"})

    if method == "GET" and path == "/brief":
        payload = await asyncio.to_thread(
            build_brief_payload,
            mi_health_db=mi_health_db,
            pad_state_path=pad_state_path,
            actions_path=actions_path,
        )
        return _json_response(200, "OK", payload)

    if method == "GET" and path == "/brief/audio":
        payload = await asyncio.to_thread(
            build_brief_payload,
            mi_health_db=mi_health_db,
            pad_state_path=pad_state_path,
            actions_path=actions_path,
        )
        try:
            mp3_path = await synthesize_brief_mp3(
                str(payload["speech_text"]),
                str(payload["audio_hash"]),
                cache_dir=tts_cache_dir,
                tts_bin=tts_bin,
                wrist_config_path=wrist_cfg_path,
            )
            audio_bytes = await asyncio.to_thread(mp3_path.read_bytes)
            return _build_http_response(200, "OK", "audio/mpeg", audio_bytes)
        except Exception as exc:
            logger.warning("wrist_brief.tts_failed err=%s", exc)
            return _json_response(503, "Service Unavailable", {"ok": False, "error": "tts_unavailable"})

    if method == "POST" and path == "/brief/action":
        try:
            req_obj = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_json"})
        if not isinstance(req_obj, dict):
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_payload"})
        action_id = str(req_obj.get("action") or "").strip()
        if not action_id:
            return _json_response(400, "Bad Request", {"ok": False, "error": "missing_action"})
        result = await handle_brief_action(
            action_id,
            mi_health_db=mi_health_db,
            pad_state_path=pad_state_path,
            actions_path=actions_path,
            ntfy_cfg_path=ntfy_cfg_path,
        )
        return _json_response(200, "OK", result)

    if method == "GET" and path == "/sentinel":
        payload = await asyncio.to_thread(
            build_sentinel_payload,
            watch_dir=watch_dir,
            mi_health_db=mi_health_db,
            pad_state_path=pad_state_path,
            actions_path=actions_path,
        )
        return _json_response(200, "OK", payload)

    if method == "GET" and path == "/sentinel/audio":
        payload = await asyncio.to_thread(
            build_sentinel_payload,
            watch_dir=watch_dir,
            mi_health_db=mi_health_db,
            pad_state_path=pad_state_path,
            actions_path=actions_path,
        )
        try:
            mp3_path = await synthesize_brief_mp3(
                str(payload["speech_text"]),
                str(payload["audio_hash"]),
                cache_dir=tts_cache_dir,
                tts_bin=tts_bin,
                wrist_config_path=wrist_cfg_path,
            )
            audio_bytes = await asyncio.to_thread(mp3_path.read_bytes)
            return _build_http_response(200, "OK", "audio/mpeg", audio_bytes)
        except Exception as exc:
            logger.warning("wrist_sentinel.tts_failed err=%s", exc)
            return _json_response(503, "Service Unavailable", {"ok": False, "error": "tts_unavailable"})

    if method == "POST" and path == "/sentinel/review":
        try:
            req_obj = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_json"})
        if not isinstance(req_obj, dict):
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_payload"})
        result = await record_sentinel_review(
            watch_dir=watch_dir,
            event_id=str(req_obj.get("event_id") or ""),
            source=str(req_obj.get("source") or ""),
            title=str(req_obj.get("title") or ""),
            verdict=str(req_obj.get("verdict") or ""),
            ntfy_cfg_path=ntfy_cfg_path,
        )
        if result.get("ok"):
            growth = await award_review_stardust(world_state_path=world_state_path, reward=5)
            result["stardust_total"] = growth["stardust_total"]
            result["bond_level"] = growth["bond_level"]
            result["bond_title"] = growth["bond_title"]
        status = 200 if result.get("ok") else 400
        reason = "OK" if status == 200 else "Bad Request"
        return _json_response(status, reason, result)

    if method == "GET" and path == "/world":
        payload = await asyncio.to_thread(
            build_world_payload,
            watch_dir=watch_dir,
            mi_health_db=mi_health_db,
            world_state_path=world_state_path,
            client_version=headers.get("x-wrist-version", ""),
        )
        return _json_response(200, "OK", payload)

    if method == "POST" and path == "/world/collect":
        try:
            req_obj = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_json"})
        if not isinstance(req_obj, dict):
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_payload"})
        result = await collect_world_orb(
            watch_dir=watch_dir,
            world_state_path=world_state_path,
            event_id=str(req_obj.get("event_id") or ""),
        )
        status = 200 if result.get("ok") else 400
        reason = "OK" if status == 200 else "Bad Request"
        return _json_response(status, reason, result)

    if method == "POST" and path == "/world/wake":
        try:
            req_obj = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_json"})
        if not isinstance(req_obj, dict):
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_payload"})
        result = await record_world_wake(
            world_state_path=world_state_path,
            method=str(req_obj.get("method") or "rub_tap"),
        )
        return _json_response(200, "OK", result)

    if method == "GET" and path == "/mind":
        payload = await asyncio.to_thread(build_mind_payload, watch_dir=watch_dir)
        return _json_response(200, "OK", payload)

    if method == "POST" and path == "/qa/answer":
        try:
            req_obj = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_json"})
        if not isinstance(req_obj, dict):
            return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_payload"})
        result = await record_qa_answer(
            watch_dir=watch_dir,
            question_id=str(req_obj.get("question_id") or ""),
            answer=str(req_obj.get("answer") or ""),
            question=str(req_obj.get("question") or ""),
            tag=str(req_obj.get("tag") or ""),
            context=str(req_obj.get("context") or ""),
            request_id=str(req_obj.get("request_id") or ""),
        )
        if result.get("ok") and not result.get("duplicate"):
            growth = await award_review_stardust(world_state_path=world_state_path, reward=5)
            result["stardust_total"] = growth["stardust_total"]
            result["bond_level"] = growth["bond_level"]
            result["bond_title"] = growth["bond_title"]
        status = 200 if result.get("ok") else 400
        reason = "OK" if status == 200 else "Bad Request"
        return _json_response(status, reason, result)

    if path == "/debug/telemetry":
        telemetry_path = world_state_path.parent / "wrist_telemetry.jsonl"
        if method == "GET":
            qs = urllib.parse.parse_qs(query, keep_blank_values=False)
            try:
                limit = int((qs.get("limit") or ["30"])[0])
            except ValueError:
                limit = 30
            kind = str((qs.get("kind") or [""])[0])
            payload = await asyncio.to_thread(read_recent_telemetry, telemetry_path, limit=limit, kind=kind)
            return _json_response(200, "OK", payload)
        if method == "POST":
            try:
                req_obj = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_json"})
            if not isinstance(req_obj, dict):
                return _json_response(400, "Bad Request", {"ok": False, "error": "invalid_payload"})
            result = await asyncio.to_thread(
                record_telemetry,
                telemetry_path,
                req_obj,
                client_version=headers.get("x-wrist-version", ""),
            )
            status = 200 if result.get("ok") else 400
            reason = "OK" if status == 200 else "Bad Request"
            return _json_response(status, reason, result)

    return _json_response(405, "Method Not Allowed", {"ok": False, "error": "method_not_allowed"})


async def handle_client(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    *,
    socket_path: str,
    token_path: Path,
    watch_dir: Path,
    mi_health_db: Path,
    pad_state_path: Path,
    actions_path: Path,
    world_state_path: Path,
    ntfy_cfg_path: Path,
    wrist_cfg_path: Path,
    tts_bin: Path,
    tts_cache_dir: Path,
) -> None:
    initial_buf = bytearray()
    header_end = -1
    try:
        while header_end < 0 and len(initial_buf) < MAX_HEADER_BYTES:
            chunk = await asyncio.wait_for(client_reader.read(4096), timeout=3.0)
            if not chunk:
                break
            initial_buf.extend(chunk)
            header_end = initial_buf.find(b"\r\n\r\n")
    except Exception:
        pass

    if not initial_buf:
        client_writer.close()
        return

    route_path = ""
    route_query = ""
    method = ""
    headers: dict[str, str] = {}
    if header_end >= 0:
        head_text = bytes(initial_buf[:header_end]).decode("latin-1", errors="replace")
        lines = head_text.split("\r\n")
        if lines:
            parts = lines[0].split()
            if len(parts) >= 2:
                method = parts[0].upper()
                if "?" in parts[1]:
                    route_path, route_query = parts[1].split("?", 1)
                else:
                    route_path = parts[1]
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

    if route_path in LOCAL_BRIEF_PATHS:
        try:
            body_start = header_end + 4
            body_buf = bytearray(initial_buf[body_start:])
            content_len = 0
            try:
                content_len = max(0, min(MAX_BODY_BYTES, int(headers.get("content-length") or "0")))
            except ValueError:
                content_len = 0
            while len(body_buf) < content_len:
                more = await asyncio.wait_for(client_reader.read(content_len - len(body_buf)), timeout=3.0)
                if not more:
                    break
                body_buf.extend(more)
            resp_bytes = await _handle_local_brief_request(
                method=method,
                path=route_path,
                query=route_query,
                headers=headers,
                body=bytes(body_buf[:content_len]),
                token_path=token_path,
                watch_dir=watch_dir,
                mi_health_db=mi_health_db,
                pad_state_path=pad_state_path,
                actions_path=actions_path,
                world_state_path=world_state_path,
                ntfy_cfg_path=ntfy_cfg_path,
                wrist_cfg_path=wrist_cfg_path,
                tts_bin=tts_bin,
                tts_cache_dir=tts_cache_dir,
            )
            client_writer.write(resp_bytes)
            await client_writer.drain()
            logger.info("%s %s -> %dB (v=%s)", method, route_path, len(resp_bytes), headers.get("x-wrist-version", "-"))
        finally:
            client_writer.close()
            try:
                await client_writer.wait_closed()
            except Exception:
                pass
        return

    # 默认：100% 原样透传至 wrist.sock（/healthz, /pad, /sprite, /decide）
    logger.info("%s %s -> proxy (v=%s)", method, route_path, headers.get("x-wrist-version", "-"))
    uds_writer: asyncio.StreamWriter | None = None
    try:
        uds_reader, uds_writer = await asyncio.wait_for(
            asyncio.open_unix_connection(socket_path),
            timeout=2.0,
        )
    except Exception as exc:
        logger.warning("Failed to connect UDS %s: %s", socket_path, exc)
        try:
            client_writer.write(
                _json_response(503, "Service Unavailable", {"ok": False, "error": "wrist_uds_offline"})
            )
            await client_writer.drain()
        except Exception:
            pass
        client_writer.close()
        return

    try:
        # 强制单请求短连接，防止 keep-alive 复用把后续 /brief 请求误透传给 wrist.sock
        if header_end >= 0:
            head_lines = bytes(initial_buf[:header_end]).decode("latin-1", errors="replace").split("\r\n")
            filtered = [head_lines[0]] + [
                ln for ln in head_lines[1:] if not ln.lower().startswith("connection:")
            ]
            filtered.append("Connection: close")
            rewritten = ("\r\n".join(filtered) + "\r\n\r\n").encode("latin-1") + bytes(initial_buf[header_end + 4 :])
            uds_writer.write(rewritten)
        else:
            uds_writer.write(bytes(initial_buf))
        await uds_writer.drain()
        if method == "GET" and route_path == "/pad":
            try:
                if uds_writer.can_write_eof():
                    uds_writer.write_eof()
            except Exception:
                pass
            raw_uds_resp = await asyncio.wait_for(uds_reader.read(65536), timeout=4.0)
            sep_idx = raw_uds_resp.find(b"\r\n\r\n")
            out_resp = raw_uds_resp
            if sep_idx > 0:
                head_part = raw_uds_resp[:sep_idx].decode("latin-1", errors="replace")
                body_part = raw_uds_resp[sep_idx + 4 :]
                first_line = head_part.split("\r\n", 1)[0]
                if " 200 " in first_line and "transfer-encoding" not in head_part.lower():
                    try:
                        pad_obj = json.loads(body_part.decode("utf-8"))
                        if isinstance(pad_obj, dict):
                            cleaned = await asyncio.to_thread(sanitize_pad_payload, pad_obj, pad_state_path)
                            if cleaned is not pad_obj:
                                new_body = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                                out_resp = _build_http_response(200, "OK", "application/json; charset=utf-8", new_body)
                    except Exception:
                        pass
            client_writer.write(out_resp)
            await client_writer.drain()
        else:
            t1 = asyncio.create_task(_pipe(client_reader, uds_writer))
            t2 = asyncio.create_task(_pipe(uds_reader, client_writer))
            await asyncio.gather(t1, t2)
    finally:
        for w in (uds_writer, client_writer):
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass


async def run_server(args: argparse.Namespace) -> None:
    data_root = Path(args.wrist_data_dir)
    token_path = data_root / "wrist_token"
    pad_state_path = data_root / "wrist_pad_state.json"
    actions_path = data_root / "wrist_brief_actions.json"
    world_state_path = data_root / "wrist_world_state.json"
    ntfy_cfg_path = data_root / "ntfy_config.json"
    wrist_cfg_path = data_root / "wrist_config.json"
    watch_dir = Path(args.watch_dir)
    mi_health_db = Path(args.mi_health_db)
    tts_bin = Path(args.tts_bin)
    tts_cache_dir = Path(args.tts_cache_dir)

    server = await asyncio.start_server(
        lambda r, w: handle_client(
            r,
            w,
            socket_path=args.socket,
            token_path=token_path,
            watch_dir=watch_dir,
            mi_health_db=mi_health_db,
            pad_state_path=pad_state_path,
            actions_path=actions_path,
            world_state_path=world_state_path,
            ntfy_cfg_path=ntfy_cfg_path,
            wrist_cfg_path=wrist_cfg_path,
            tts_bin=tts_bin,
            tts_cache_dir=tts_cache_dir,
        ),
        host=args.bind,
        port=args.port,
        reuse_address=True,
    )
    logger.info(
        "Listening on tcp://%s:%d -> unix://%s (+ /world, /mind, /qa/answer, /sentinel)",
        args.bind,
        args.port,
        args.socket,
    )
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)
    async with server:
        await stop_event.wait()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=12237)
    ap.add_argument("--socket", default="/home/namei/.akashic/workspace/runtime/wrist.sock")
    ap.add_argument("--wrist-data-dir", default="/home/namei/.akashic/workspace/plugin-data/wrist-local")
    ap.add_argument("--watch-dir", default=str(DEFAULT_WATCH_DIR))
    ap.add_argument(
        "--mi-health-db",
        default="/home/namei/.akashic/workspace/plugin-data/mi_health-local/mi_health.sqlite3",
    )
    ap.add_argument("--tts-bin", default=str(DEFAULT_TTS_BIN))
    ap.add_argument("--tts-cache-dir", default=str(DEFAULT_TTS_CACHE_DIR))
    args = ap.parse_args()
    asyncio.run(run_server(args))


if __name__ == "__main__":
    main()
