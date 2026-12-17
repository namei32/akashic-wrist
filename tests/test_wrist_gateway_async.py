#!/usr/bin/env python3
"""Regression tests for non-blocking gateway offloading and state concurrency safety.

Runs purely on the Python standard library (zero external deps, isolated temp dirs,
zero port binding, zero impact on live akashic-core / workspace files).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import auto_sideload_watch  # noqa: E402
import wrist_diag_service  # noqa: E402
import wrist_mind_engine  # noqa: E402
import wrist_uds_bridge  # noqa: E402
import wrist_world_engine  # noqa: E402

CST = timezone(timedelta(hours=8))


async def _socketpair_streams() -> tuple[
    tuple[asyncio.StreamReader, asyncio.StreamWriter],
    tuple[asyncio.StreamReader, asyncio.StreamWriter],
]:
    s1, s2 = socket.socketpair()
    r1, w1 = await asyncio.open_connection(sock=s1)
    r2, w2 = await asyncio.open_connection(sock=s2)
    return (r1, w1), (r2, w2)


async def _handle_mock_uds(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        data = await asyncio.wait_for(reader.read(4096), timeout=2.0)
        req_line = data.split(b"\r\n", 1)[0].decode("latin-1", errors="replace")
        path = req_line.split()[1] if len(req_line.split()) >= 2 else "/"
        if path == "/healthz":
            body = b'{"ok":true,"source":"uds"}'
        elif path == "/pad":
            body = b'{"ok":true,"proposal":null,"source":"uds"}'
        else:
            body = b'{"ok":true}'
        resp = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: application/json\r\n"
            + f"Content-Length: {len(body)}\r\n".encode("ascii")
            + b"Connection: close\r\n\r\n"
            + body
        )
        writer.write(resp)
        await writer.drain()
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def _bridge_http_request(
    fx: dict[str, Path],
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict[str, object] | None = None,
) -> tuple[int, dict[str, object], float]:
    t0 = time.perf_counter()
    (client_r, client_w), (server_r, server_w) = await _socketpair_streams()
    server_task = asyncio.create_task(
        wrist_uds_bridge.handle_client(
            server_r,
            server_w,
            socket_path=str(fx["sock_path"]),
            token_path=fx["token_path"],
            watch_dir=fx["watch_dir"],
            mi_health_db=fx["mi_health_db"],
            pad_state_path=fx["pad_state_path"],
            actions_path=fx["actions_path"],
            world_state_path=fx["world_state_path"],
            ntfy_cfg_path=fx["ntfy_cfg_path"],
            wrist_cfg_path=fx["wrist_cfg_path"],
            tts_bin=fx["tts_bin"],
            tts_cache_dir=fx["tts_cache_dir"],
        )
    )
    try:
        raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
        lines = [
            f"{method} {path} HTTP/1.1",
            "Host: localhost",
            "Connection: close",
            "X-Wrist-Version: 0.16.0",
        ]
        if token is not None:
            lines.append(f"Authorization: Bearer {token}")
        if raw_body:
            lines.append("Content-Type: application/json")
            lines.append(f"Content-Length: {len(raw_body)}")
        req = ("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + raw_body
        client_w.write(req)
        await client_w.drain()
        raw_resp = await client_r.read()
    finally:
        client_w.close()
        try:
            await client_w.wait_closed()
        except Exception:
            pass
        await server_task
    elapsed = time.perf_counter() - t0
    head, _, payload_bytes = raw_resp.partition(b"\r\n\r\n")
    status_line = head.split(b"\r\n", 1)[0].decode("latin-1", errors="replace")
    status_code = int(status_line.split()[1])
    payload = json.loads(payload_bytes.decode("utf-8")) if payload_bytes else {}
    return status_code, payload, elapsed


class WristGatewayAsyncTests(unittest.TestCase):
    def _setup_fixture(self, root: Path) -> dict[str, Path]:
        watch_dir = root / "watch"
        data_dir = root / "wrist-local"
        watch_dir.mkdir(parents=True, exist_ok=True)
        (watch_dir / "events").mkdir(parents=True, exist_ok=True)
        (watch_dir / "log").mkdir(parents=True, exist_ok=True)
        (watch_dir / "journal").mkdir(parents=True, exist_ok=True)
        data_dir.mkdir(parents=True, exist_ok=True)

        now = datetime.now(CST)
        today_str = now.strftime("%Y-%m-%d")
        now_iso = now.isoformat(timespec="seconds")

        token_path = data_dir / "wrist_token"
        token_path.write_text("test-secret-token-123\n", encoding="utf-8")

        events = [
            {
                "id": "e1001",
                "source": "phone.media",
                "at": now_iso,
                "title": "Apple Music [playing] 红豆",
                "text": "红豆 · 王菲",
                "state": True,
            },
            {
                "id": "e1002",
                "source": "ambient-today",
                "at": now_iso,
                "title": "合肥小雪 1°C",
                "text": "小雪 1°C",
                "state": True,
            },
            {
                "id": "e1003",
                "source": "local-workspace",
                "at": now_iso,
                "title": "更新了 Akashic 笔记",
                "text": "docs/notes.md",
            },
            {
                "id": "e1004",
                "source": "phone.delivery",
                "at": now_iso,
                "title": "外卖已送达",
                "text": "美团外卖已送达",
            },
        ]
        (watch_dir / "events" / f"{today_str}.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n",
            encoding="utf-8",
        )
        (watch_dir / "wrist-questions.json").write_text(
            json.dumps(
                {
                    "questions": [
                        {
                            "id": "q_sleep_01",
                            "tag": "作息猜测",
                            "mood": "sleepy",
                            "question": "最近经常一点后才睡是因为项目冲刺吗？",
                            "context": "观察：连续三天 01:00 后入睡",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (watch_dir / "WATCH.md").write_text(
            "## 叫醒我\n- [到 2026-12-30] 外卖取餐码到了叫我\n\n## 留意\n- 深夜 23:00 后不打扰\n",
            encoding="utf-8",
        )
        (watch_dir / "cases.md").write_text("- 12-15 深夜普通消息一律静音\n", encoding="utf-8")
        (watch_dir / "journal" / f"{today_str}.md").write_text("- 今日测试记录\n", encoding="utf-8")

        return {
            "watch_dir": watch_dir,
            "data_dir": data_dir,
            "token_path": token_path,
            "world_state_path": data_dir / "wrist_world_state.json",
            "mi_health_db": data_dir / "missing_mi_health.sqlite3",
            "pad_state_path": data_dir / "wrist_pad_state.json",
            "actions_path": data_dir / "wrist_brief_actions.json",
            "ntfy_cfg_path": data_dir / "ntfy_config.json",
            "wrist_cfg_path": data_dir / "wrist_config.json",
            "tts_bin": data_dir / "edge-tts",
            "tts_cache_dir": data_dir / "tts_cache",
            "sock_path": root / "wrist.sock",
        }

    def test_world_slow_lyrics_does_not_block_pad_or_healthz(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory(prefix="wrist_gw_", dir="/tmp") as td:
                fx = self._setup_fixture(Path(td))
                uds_tasks: list[asyncio.Task[None]] = []

                async def _fake_open_unix_connection(_path: str) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
                    (bridge_r, bridge_w), (uds_r, uds_w) = await _socketpair_streams()
                    uds_tasks.append(asyncio.create_task(_handle_mock_uds(uds_r, uds_w)))
                    return bridge_r, bridge_w

                def _slow_lyrics(*_args: object, **_kwargs: object) -> dict[str, object]:
                    time.sleep(0.55)
                    return {
                        "track": "红豆",
                        "artist": "王菲",
                        "source": "mock",
                        "elapsed_ms": 0,
                        "lines": [[0, "还没好好的感受"]],
                    }

                with (
                    mock.patch.object(asyncio, "open_unix_connection", side_effect=_fake_open_unix_connection),
                    mock.patch.object(wrist_world_engine, "get_synced_lyrics_window", side_effect=_slow_lyrics),
                ):
                    world_task = asyncio.create_task(
                        _bridge_http_request(fx, "GET", "/world", token="test-secret-token-123")
                    )
                    await asyncio.sleep(0.05)

                    pad_status, pad_body, pad_elapsed = await _bridge_http_request(
                        fx, "GET", "/pad", token="test-secret-token-123"
                    )
                    hz_status, hz_body, hz_elapsed = await _bridge_http_request(fx, "GET", "/healthz")
                    mind_status, mind_body, mind_elapsed = await _bridge_http_request(
                        fx, "GET", "/mind", token="test-secret-token-123"
                    )
                    world_status, world_body, world_elapsed = await world_task
                    if uds_tasks:
                        await asyncio.gather(*uds_tasks)

                self.assertEqual(pad_status, 200)
                self.assertEqual(pad_body.get("source"), "uds")
                self.assertLess(pad_elapsed, 0.25, f"/pad was blocked by /world: {pad_elapsed:.3f}s")

                self.assertEqual(hz_status, 200)
                self.assertEqual(hz_body.get("source"), "uds")
                self.assertLess(hz_elapsed, 0.25, f"/healthz was blocked by /world: {hz_elapsed:.3f}s")

                self.assertEqual(mind_status, 200)
                self.assertIn("qa", mind_body)
                self.assertLess(mind_elapsed, 0.25, f"/mind was blocked by /world: {mind_elapsed:.3f}s")

                self.assertEqual(world_status, 200)
                self.assertGreaterEqual(world_elapsed, 0.5)
                self.assertEqual(world_body["activity"]["mode"], "music")
                self.assertEqual(world_body["lyrics"]["source"], "mock")

        asyncio.run(_run())

    def test_concurrent_passive_badge_and_stardust_writes_preserve_all_updates(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory(prefix="wrist_gw_", dir="/tmp") as td:
                fx = self._setup_fixture(Path(td))
                orig_unlock = wrist_world_engine._unlock_passive_badges_atomic

                def _delayed_unlock(state_path: Path, badge_ids: list[str], now_ts: int) -> list[str]:
                    time.sleep(0.12)
                    return orig_unlock(state_path, badge_ids, now_ts)

                with (
                    mock.patch.object(wrist_world_engine, "get_synced_lyrics_window", return_value=None),
                    mock.patch.object(wrist_world_engine, "_unlock_passive_badges_atomic", side_effect=_delayed_unlock),
                ):
                    world_coro = asyncio.to_thread(
                        wrist_world_engine.build_world_payload,
                        watch_dir=fx["watch_dir"],
                        mi_health_db=fx["mi_health_db"],
                        world_state_path=fx["world_state_path"],
                    )
                    c1 = wrist_world_engine.collect_world_orb(
                        watch_dir=fx["watch_dir"],
                        world_state_path=fx["world_state_path"],
                        event_id="e1003",
                    )
                    c2 = wrist_world_engine.collect_world_orb(
                        watch_dir=fx["watch_dir"],
                        world_state_path=fx["world_state_path"],
                        event_id="e1004",
                    )
                    a1 = wrist_world_engine.award_review_stardust(
                        world_state_path=fx["world_state_path"],
                        reward=5,
                    )
                    _w, r1, r2, _a = await asyncio.gather(world_coro, c1, c2, a1)

                expected_stardust = int(r1["reward"]) + int(r2["reward"]) + 5
                saved = json.loads(fx["world_state_path"].read_text(encoding="utf-8"))
                self.assertEqual(saved["stardust_total"], expected_stardust)
                self.assertIn("e1003", saved["collected_event_ids"])
                self.assertIn("e1004", saved["collected_event_ids"])
                self.assertIn("music_lover", saved["unlocked_badges"])
                self.assertIn("first_snow", saved["unlocked_badges"])

        asyncio.run(_run())

    def test_qa_answer_idempotency_auth_and_mind_schema(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory(prefix="wrist_gw_", dir="/tmp") as td:
                fx = self._setup_fixture(Path(td))
                s_unauth, _, _ = await _bridge_http_request(fx, "GET", "/mind", token="wrong-token")
                self.assertEqual(s_unauth, 401)
                s_missing, _, _ = await _bridge_http_request(fx, "GET", "/world")
                self.assertEqual(s_missing, 401)

                s_mind, mind, _ = await _bridge_http_request(fx, "GET", "/mind", token="test-secret-token-123")
                self.assertEqual(s_mind, 200)
                self.assertEqual(mind["qa"]["pending_count"], 1)
                self.assertEqual(mind["qa"]["questions"][0]["id"], "q_sleep_01")
                self.assertIn("memory", mind)
                self.assertIn("funnel", mind)
                self.assertIn("decisions", mind)

                s_a1, a1, _ = await _bridge_http_request(
                    fx,
                    "POST",
                    "/qa/answer",
                    token="test-secret-token-123",
                    body={"question_id": "q_sleep_01", "answer": "yes", "request_id": "req-1"},
                )
                self.assertEqual(s_a1, 200)
                self.assertTrue(a1["ok"])
                self.assertFalse(a1["duplicate"])
                self.assertEqual(a1["stardust_total"], 5)

                s_a2, a2, _ = await _bridge_http_request(
                    fx,
                    "POST",
                    "/qa/answer",
                    token="test-secret-token-123",
                    body={"question_id": "q_sleep_01", "answer": "no", "request_id": "req-2"},
                )
                self.assertEqual(s_a2, 200)
                self.assertTrue(a2["ok"])
                self.assertTrue(a2["duplicate"])
                self.assertNotIn("stardust_total", a2)

                saved = json.loads(fx["world_state_path"].read_text(encoding="utf-8"))
                self.assertEqual(saved["stardust_total"], 5)

                s_mind2, mind2, _ = await _bridge_http_request(fx, "GET", "/mind", token="test-secret-token-123")
                self.assertEqual(s_mind2, 200)
                self.assertEqual(mind2["qa"]["pending_count"], 0)
                self.assertEqual(mind2["qa"]["answered_total"], 1)

        asyncio.run(_run())

    def test_multi_event_loop_lock_safety(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wrist_gw_", dir="/tmp") as td:
            fx = self._setup_fixture(Path(td))
            r1 = asyncio.run(
                wrist_mind_engine.record_qa_answer(
                    watch_dir=fx["watch_dir"],
                    question_id="q_sleep_01",
                    answer="unsure",
                )
            )
            r2 = asyncio.run(
                wrist_world_engine.award_review_stardust(
                    world_state_path=fx["world_state_path"],
                    reward=5,
                )
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(r2["stardust_total"], 5)

    def test_tuning_clamping_expiry_and_world_injection(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory(prefix="wrist_gw_", dir="/tmp") as td:
                fx = self._setup_fixture(Path(td))
                tuning_path = fx["data_dir"] / "wrist_tuning.json"

                # Without tuning file, GET /world omits tuning block (0-byte overhead)
                with mock.patch.object(wrist_world_engine, "get_synced_lyrics_window", return_value=None):
                    s0, w0, _ = await _bridge_http_request(fx, "GET", "/world", token="test-secret-token-123")
                self.assertEqual(s0, 200)
                self.assertNotIn("tuning", w0)

                # Expired diag window & out-of-range values are clamped / stripped safely
                now_ts = int(time.time())
                tuning_path.write_text(
                    json.dumps(
                        {
                            "poll_ms": 1000,  # clamped to 4000
                            "accel_ratio": 9.9,  # clamped to 2.0
                            "lyric_offset_ms": 1500,
                            "diag_until_ts": now_ts - 10,  # expired -> dropped
                            "diag_sensor": True,  # dropped with expired window
                        }
                    ),
                    encoding="utf-8",
                )
                with mock.patch.object(wrist_world_engine, "get_synced_lyrics_window", return_value=None):
                    s1, w1, _ = await _bridge_http_request(fx, "GET", "/world", token="test-secret-token-123")
                self.assertEqual(s1, 200)
                self.assertEqual(w1["tuning"]["poll_ms"], 4000)
                self.assertEqual(w1["tuning"]["accel_ratio"], 2.0)
                self.assertEqual(w1["tuning"]["lyric_offset_ms"], 1500)
                self.assertNotIn("diag_until_ts", w1["tuning"])
                self.assertNotIn("diag_sensor", w1["tuning"])

                # Active diag window exposes diag_until_ts + diag_sensor
                tuning_path.write_text(
                    json.dumps({"diag_until_ts": now_ts + 600, "diag_sensor": True}),
                    encoding="utf-8",
                )
                with mock.patch.object(wrist_world_engine, "get_synced_lyrics_window", return_value=None):
                    s2, w2, _ = await _bridge_http_request(fx, "GET", "/world", token="test-secret-token-123")
                self.assertEqual(s2, 200)
                self.assertEqual(w2["tuning"]["diag_until_ts"], now_ts + 600)
                self.assertTrue(w2["tuning"]["diag_sensor"])

        asyncio.run(_run())

    def test_debug_telemetry_auth_validation_and_query(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory(prefix="wrist_gw_", dir="/tmp") as td:
                fx = self._setup_fixture(Path(td))

                s_unauth, _, _ = await _bridge_http_request(
                    fx, "POST", "/debug/telemetry", body={"kind": "sensor", "data": {"hz": 11.2}}
                )
                self.assertEqual(s_unauth, 401)

                s_bad, bad, _ = await _bridge_http_request(
                    fx,
                    "POST",
                    "/debug/telemetry",
                    token="test-secret-token-123",
                    body={"kind": "exec_cmd", "data": {"cmd": "rm -rf /"}},
                )
                self.assertEqual(s_bad, 400)
                self.assertFalse(bad["ok"])

                s_ok, ok_body, _ = await _bridge_http_request(
                    fx,
                    "POST",
                    "/debug/telemetry",
                    token="test-secret-token-123",
                    body={
                        "kind": "sensor",
                        "page_idx": 0,
                        "mode": "ambient_life",
                        "battery_pct": 84,
                        "data": {"hz": 11.4, "baseline": 9.812, "max_delta": 7.25, "nested": {"dropped": True}},
                    },
                )
                self.assertEqual(s_ok, 200)
                self.assertTrue(ok_body["ok"])

                s_sess, _, _ = await _bridge_http_request(
                    fx,
                    "POST",
                    "/debug/telemetry",
                    token="test-secret-token-123",
                    body={"kind": "session", "page_idx": 1, "mode": "music", "battery_pct": 83, "data": {"fg_ms": 12400}},
                )
                self.assertEqual(s_sess, 200)

                s_get, got, _ = await _bridge_http_request(
                    fx, "GET", "/debug/telemetry?kind=sensor&limit=10", token="test-secret-token-123"
                )
                self.assertEqual(s_get, 200)
                self.assertEqual(got["count"], 1)
                item = got["items"][0]
                self.assertEqual(item["version"], "0.16.0")
                self.assertEqual(item["data"]["baseline"], 9.812)
                self.assertNotIn("nested", item["data"])

                tel_path = fx["data_dir"] / "wrist_telemetry.jsonl"
                self.assertEqual(tel_path.stat().st_mode & 0o777, 0o600)

        asyncio.run(_run())

    def test_sideload_gates_and_finally_recovery(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wrist_sl_", dir="/tmp") as td:
            root = Path(td)
            good_rpk = root / "com.akashic.wrist.release.0.17.1.rpk"
            bad_rpk = root / "bad_debug.rpk"
            state_path = root / "sideload_state.json"

            with zipfile.ZipFile(good_rpk, "w") as zf:
                zf.writestr(
                    "manifest.json",
                    json.dumps(
                        {
                            "package": "com.akashic.wrist",
                            "versionName": "0.17.1",
                            "versionCode": 21,
                            "packageInfo": {"toolkit": "1.1.4", "component": False},
                            "config": {"debug": False},
                        }
                    ),
                )
            with zipfile.ZipFile(bad_rpk, "w") as zf:
                zf.writestr(
                    "manifest.json",
                    json.dumps(
                        {
                            "package": "com.akashic.wrist",
                            "versionName": "0.17.1",
                            "packageInfo": {"toolkit": "2.0.5", "component": True},
                            "config": {"debug": True},
                        }
                    ),
                )

            # Reject unsafe debug/component=true RPK
            with self.assertRaises(auto_sideload_watch.SideloadGateError):
                auto_sideload_watch.verify_rpk_artifact(bad_rpk)

            # Dry run succeeds for verified RPK
            dry = auto_sideload_watch.run_sideload(
                rpk_path=good_rpk, state_path=state_path, dry_run=True
            )
            self.assertTrue(dry["ok"])
            self.assertEqual(dry["artifact"]["version"], "0.17.1")

            # Simulate mid-flight failure AFTER pm disable-user and verify finally ALWAYS recovers AstroBox + com.mi.health
            calls: list[list[str]] = []

            def _fake_adb(_bin: str, _serial: str, args: list[str], *, timeout: int = 20) -> subprocess.CompletedProcess[str]:
                calls.append(args)
                if args == ["devices", "-l"]:
                    return subprocess.CompletedProcess(
                        args,
                        0,
                        stdout="List of devices attached\n192.168.31.110:32801   device product:houji model:23127PN0CC\n",
                        stderr="",
                    )
                if args == ["shell", "dumpsys", "power"]:
                    return subprocess.CompletedProcess(args, 0, stdout="  mWakefulness=Awake\n", stderr="")
                if args == ["shell", "dumpsys", "bluetooth_manager"]:
                    return subprocess.CompletedProcess(
                        args,
                        0,
                        stdout="XX:23:AB [ DUAL ] [ACL BR/EDR:N LE:N] REDMI Watch 6 23AB\n",
                        stderr="",
                    )
                if args[:3] == ["shell", "cat", auto_sideload_watch.PHONE_UI_XML]:
                    return subprocess.CompletedProcess(
                        args,
                        0,
                        stdout='<hierarchy><node text="重新连接 REDMI Watch 6" enabled="true" bounds="[42,945][606,1032]" /></hierarchy>',
                        stderr="",
                    )
                if args[:3] == ["shell", "input", "tap"]:
                    raise RuntimeError("simulated_tap_crash_after_disable")
                return subprocess.CompletedProcess(args, 0, stdout="ok", stderr="")

            with self.assertRaises(RuntimeError):
                auto_sideload_watch.run_sideload(
                    rpk_path=good_rpk,
                    state_path=state_path,
                    wait_install_sec=0,
                    reconnect_timeout_sec=0,
                    adb_runner=_fake_adb,
                    sleep_fn=lambda _s: None,
                )

            self.assertIn(["shell", "am", "force-stop", auto_sideload_watch.ASTROBOX_PKG], calls)
            self.assertIn(["shell", "pm", "enable", auto_sideload_watch.MI_HEALTH_PKG], calls)
            self.assertTrue(any(auto_sideload_watch.MI_HEALTH_PKG in c and "monkey" in c for c in calls))

            # Immediate retry must be blocked by 4-hour Bond cooldown lock
            with self.assertRaises(auto_sideload_watch.SideloadGateError):
                auto_sideload_watch.run_sideload(
                    rpk_path=good_rpk,
                    state_path=state_path,
                    dry_run=True,
                )

    def test_sideload_sg7_uiautomator_happy_path_and_parsers(self) -> None:
        # Pure parser assertions
        bt_conn = auto_sideload_watch._parse_watch_bt_status(
            "  XX:23:AB [ DUAL ] [ACL BR/EDR:Y LE:N] REDMI Watch 6 23AB\n"
        )
        self.assertTrue(bt_conn["found"] and bt_conn["acl_connected"] is True)
        bt_disc = auto_sideload_watch._parse_watch_bt_status(
            "  XX:23:AB [ DUAL ] [ACL BR/EDR:N LE:N] REDMI Watch 6 23AB\n"
        )
        self.assertTrue(bt_disc["found"] and bt_disc["acl_connected"] is False)

        acts = auto_sideload_watch._parse_live_activity_logcat(
            "\n".join(
                [
                    "I LiveActivity: Live activity b87fa7dc-54f3-4af2-859b-6ef691fc8765 created.",
                    "D LiveActivity: Building notification for activity: b87fa7dc-54f3-4af2-859b-6ef691fc8765, state: {percent=68, progress=0.686}",
                    "D LiveActivity: Building notification for activity: b87fa7dc-54f3-4af2-859b-6ef691fc8765, state: {percent=100, progress=1}",
                    "I LiveActivity: Live activity b87fa7dc-54f3-4af2-859b-6ef691fc8765 removed successfully.",
                ]
            )
        )
        self.assertEqual(acts["b87fa7dc-54f3-4af2-859b-6ef691fc8765"]["max_percent"], 100)
        self.assertTrue(acts["b87fa7dc-54f3-4af2-859b-6ef691fc8765"]["removed"])

        with tempfile.TemporaryDirectory(prefix="wrist_sl_ok_", dir="/tmp") as td:
            root = Path(td)
            good_rpk = root / "com.akashic.wrist.release.0.17.1.rpk"
            state_path = root / "sideload_state.json"
            with zipfile.ZipFile(good_rpk, "w") as zf:
                zf.writestr(
                    "manifest.json",
                    json.dumps(
                        {
                            "package": "com.akashic.wrist",
                            "versionName": "0.17.1",
                            "versionCode": 21,
                            "packageInfo": {"toolkit": "1.1.4", "component": False},
                            "config": {"debug": False},
                        }
                    ),
                )

            ui_sequence = [
                # 0. AstroBox cold-start splash (must poll until home UI is ready!)
                '<hierarchy><node text="" enabled="true" bounds="[0,0][1200,2670]" /></hierarchy>',
                # 1. AstroBox home rendered (disconnected) -> triggers Mi Health disable + ACL release
                '<hierarchy><node text="重新连接 REDMI Watch 6" enabled="true" bounds="[42,945][606,1032]" /></hierarchy>',
                # 2. Re-check after ACL release -> tap 重新连接
                '<hierarchy><node text="重新连接 REDMI Watch 6" enabled="true" bounds="[42,945][606,1032]" /></hierarchy>',
                # 3. AstroBox home connected -> tap 安装快应用
                '<hierarchy><node text="已连接 REDMI Watch 6" enabled="true" bounds="[54,951][552,1026]" /><node text="安装快应用" enabled="true" bounds="[327,1065][588,1275]" /></hierarchy>',
                # 4. Picker initial screen (最近 tab -> tap 浏览)
                '<hierarchy><node text="浏览" enabled="true" bounds="[600,369][1155,473]" /></hierarchy>',
                # 5. Picker 浏览 tab -> tap 下载
                '<hierarchy><node text="下载" resource-id="com.android.fileexplorer:id/entry_name" enabled="true" bounds="[214,1202][1071,1268]" /></hierarchy>',
                # 6. Picker 下载 list -> select target RPK
                '<hierarchy><node text="com.akashic.wrist.release.0.17.1.rpk" enabled="true" bounds="[257,687][999,826]" /></hierarchy>',
                # 7. Picker selected -> tap 确定
                '<hierarchy><node text="确定" resource-id="com.android.fileexplorer:id/btnConfirm" enabled="true" bounds="[931,2453][1139,2563]" /></hierarchy>',
            ]
            bt_calls = 0
            ui_idx = 0
            lc_calls = 0
            taps: list[tuple[str, str]] = []

            def _happy_adb(_bin: str, _serial: str, args: list[str], *, timeout: int = 20) -> subprocess.CompletedProcess[str]:
                nonlocal bt_calls, ui_idx, lc_calls
                if args == ["devices", "-l"]:
                    return subprocess.CompletedProcess(
                        args, 0, stdout="List of devices attached\n192.168.31.110:32801   device product:houji\n", stderr=""
                    )
                if args == ["shell", "dumpsys", "power"]:
                    return subprocess.CompletedProcess(args, 0, stdout="  mWakefulness=Awake\n", stderr="")
                if args == ["shell", "dumpsys", "bluetooth_manager"]:
                    bt_calls += 1
                    # 1st call still connected, 2nd released, 3rd (in finally) reconnected!
                    if bt_calls == 1:
                        out = "  XX:23:AB [ DUAL ] [ACL BR/EDR:Y LE:N] REDMI Watch 6 23AB\n"
                    elif bt_calls == 2:
                        out = "  XX:23:AB [ DUAL ] [ACL BR/EDR:N LE:N] REDMI Watch 6 23AB\n"
                    else:
                        out = "  XX:23:AB [ DUAL ] [ACL BR/EDR:Y LE:N] REDMI Watch 6 23AB\n"
                    return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")
                if args[:3] == ["shell", "cat", auto_sideload_watch.PHONE_UI_XML]:
                    xml_out = ui_sequence[min(ui_idx, len(ui_sequence) - 1)]
                    ui_idx += 1
                    return subprocess.CompletedProcess(args, 0, stdout=xml_out, stderr="")
                if args[:3] == ["shell", "input", "tap"]:
                    taps.append((args[3], args[4]))
                    return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
                if args == ["shell", "pidof", auto_sideload_watch.ASTROBOX_PKG]:
                    return subprocess.CompletedProcess(args, 0, stdout="12676\n", stderr="")
                if args and args[0] == "logcat":
                    lc_calls += 1
                    if lc_calls == 1:
                        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
                    if lc_calls == 2:
                        return subprocess.CompletedProcess(
                            args,
                            0,
                            stdout=(
                                "I LiveActivity: Live activity new-uid-1111 created.\n"
                                "D LiveActivity: Building notification for activity: new-uid-1111, state: {percent=56, progress=0.56}\n"
                            ),
                            stderr="",
                        )
                    return subprocess.CompletedProcess(
                        args,
                        0,
                        stdout=(
                            "I LiveActivity: Live activity new-uid-1111 created.\n"
                            "D LiveActivity: Building notification for activity: new-uid-1111, state: {percent=100, progress=1}\n"
                            "I LiveActivity: Live activity new-uid-1111 removed successfully.\n"
                        ),
                        stderr="",
                    )
                return subprocess.CompletedProcess(args, 0, stdout="ok", stderr="")

            res = auto_sideload_watch.run_sideload(
                rpk_path=good_rpk,
                state_path=state_path,
                wait_install_sec=20,
                adb_runner=_happy_adb,
                sleep_fn=lambda _s: None,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], "installed_100pct")
            self.assertTrue(res["bt_reconnected"])
            # Tapped: reconnect, 安装快应用, 浏览, 下载, rpk, 确定 (6 taps)
            self.assertEqual(len(taps), 6)
            self.assertIn("live_activity:100pct(uid=new-uid-)", res["steps"])
            self.assertIn("reenabled:com.mi.health", res["steps"])
            self.assertIn("bt_reconnected:True", res["steps"])

    def test_mind_plan1_watch_memory_watching_and_trail_contract(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wrist_mind_p1_", dir="/tmp") as td:
            root = Path(td)
            fx = self._setup_fixture(root)
            watch_dir = fx["watch_dir"]
            mem_topics = root / "memory" / "topics"
            mem_topics.mkdir(parents=True, exist_ok=True)

            now = datetime(2026, 12, 16, 18, 20, 0, tzinfo=CST)
            today_str = now.strftime("%Y-%m-%d")

            (mem_topics / "user-current.md").write_text(
                "---\nupdated: 2026-12-16\n---\n"
                "- **作息与日常节律**：他仍是长夜型作息，白天常驻创客空间（12-01 至 12-16 跨会话时间线）。\n"
                "- **两条主线**：求职与科研并行，25 家已投岗位在等回复（12-16 仓库核查）。\n"
                "- **对助手的期待**：反感机械打扰，看重自然惦记。\n",
                encoding="utf-8",
            )
            (watch_dir / "WATCH.md").write_text(
                "## 叫醒我\n"
                "- [长期] 每天静默采集数据，不打扰用户\n"
                "- [phone.job] BOSS 直聘有 HR 真人回复或面试邀约时叫我\n"
                "- [ambient-today] 明晚若有降雨、降雪或明显降温，睡前提醒带伞添衣\n"
                "- [资讯] OpenAI 发布新一代 GPT 正式模型时叫我\n\n"
                "## 留意\n"
                "- 深夜 23:00 后非急事不打扰\n"
                "- 组会期间保持静音\n",
                encoding="utf-8",
            )
            (watch_dir / "log" / f"{today_str}.md").write_text(
                "- 05:06 整理记忆：complete\n"
                "- 09:30 #e2001 [phone.media] Apple Music [playing] 红豆 → log｜常规听歌不打扰（deepseek-flash）\n"
                "- 10:05 #e2002 [arXiv AI] Agent Memory Architecture → inbox｜值得晚间细看（deepseek-flash）\n"
                "- 10:09 记忆改动：+ - BOSS 直聘给 HR 发首条打招呼语要自然直奔主题，严禁自称“同学”（用户觉得尬），不要在聊天里补发更正消息，联系 test@example.com 或 13812345678（2026-12-16）。\n"
                "- 10:09 记忆改动：+ - 执行任务后须自检结果，遇待批或受阻及时汇报。\n"
                "- 10:09 记忆改动：- - 执行任务后须自检结果（如 CI），遇待批、失败或受阻及时汇报。\n"
                "- 10:09 记忆改动：+ - 旧条文重排不应混入今日新记（2026-11-28）。\n"
                "- 12:15 #e2003 [phone.delivery] 美团外卖已送达 → wake｜午饭到了及时提醒（deepseek-flash）\n",
                encoding="utf-8",
            )
            (watch_dir / "trail.md").write_text(
                f"- [{today_str} 05:06] 整理记忆｜改了：memory/topics/user-current.md\n"
                f"- [{today_str} 10:09] 叫醒主 Agent｜对他说：昨晚排队的传音控股「Agent开发实习生」（上海张江，240-260/天）刚补投了\n"
                f"- [{today_str} 14:20] 待看列表｜去过：arxiv.org、huggingface.co\n",
                encoding="utf-8",
            )
            (watch_dir / "wrist-answers.jsonl").write_text(
                json.dumps(
                    {
                        "ts": int(now.timestamp()) - 600,
                        "at": "2026-12-16T18:10:00+08:00",
                        "question_id": "q_food_1",
                        "tag": "外卖口味",
                        "question": "挑外卖时是不是优先避开重油重辣？",
                        "answer": "yes",
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )

            payload = wrist_mind_engine.build_mind_payload(watch_dir=watch_dir, now=now)
            raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.assertLess(len(raw_json), 3200, f"/mind payload too large: {len(raw_json)}B")
            self.assertEqual(payload["schema_version"], 3)

            mem = payload["memory"]
            self.assertEqual(mem["status_pill"], "05:06 已整理记忆")
            self.assertEqual(mem["wake_rules"], 3)
            self.assertEqual(mem["care_rules"], 2)
            self.assertIn("今日巡守", mem["patrol_line"])
            self.assertIn("挡掉", mem["patrol_line"])

            # Verify watching_items orders & job_waiting_n enrichment
            self.assertGreaterEqual(len(mem["watching_items"]), 3)
            self.assertEqual(mem["watching_items"][0]["chip"], "BOSS")
            self.assertIn("25 家已投岗位", mem["watching_items"][0]["title"])
            self.assertEqual(mem["watching_items"][1]["chip"], "天气")

            # Verify trail_items footprints
            self.assertTrue(any("补投传音控股" in t for t in mem["trail_items"]), mem["trail_items"])
            self.assertTrue(any("05:06 整理记忆" in t for t in mem["trail_items"]), mem["trail_items"])

            # Verify milestones assembly + PII scrubbing + old-date filtering
            ms = mem["milestones"]
            self.assertGreaterEqual(len(ms), 4)
            self.assertEqual(ms[0]["tag"], "今日新记")
            self.assertEqual(ms[0]["tone"], "new")
            self.assertIn("不让你尬", ms[0]["lesson"])
            self.assertNotIn("test@example.com", ms[0]["lesson"])
            self.assertNotIn("13812345678", ms[0]["lesson"])
            self.assertFalse(any("旧条文重排" in m["lesson"] for m in ms))
            self.assertFalse(any("执行任务后须自检" in m["lesson"] for m in ms))
            self.assertTrue(any(m["tag"] == "腕上印证" and m["tone"] == "qa" for m in ms))
            self.assertTrue(any(m["tone"] == "portrait" for m in ms))

    def test_mdns_adb_srv_parser_and_auto_reconnect(self) -> None:
        # Real captured RFC 6762 mDNS packet from Xiaomi 14 (_adb-tls-connect._tcp.local, port 35443)
        real_pkt = bytes.fromhex(
            "000084000000000100000007"
            "105F6164622D746C732D636F6E6E656374045F746370056C6F63616C00000C0001000011940016"
            "136164622D32346566393336352D43794A757541C00C"
            "10416E64726F69645F4E33463458373637C022001C8001000000780010FE8000000000000014155BFFFE0EC076"
            "C049002F8001000000780008C049000440000008"
            "C049001C800100000078001024098A3105D2843114155BFFFE0EC076"
            "C0330010800100001194004414676976656E5F6E616D653D5869616F6D692031340F73657269616C3D323465663933363505763D322E30086170693D33372E300F6E616D653D3233313237504E304343"
            "C033002F8001000000780009C03300050000800040"
            "C04900018001000000780004C0A81F6E"
            "C03300218001000000780008000000008A73C049"
        )
        parsed = auto_sideload_watch._parse_mdns_adb_packet("192.168.31.110", real_pkt)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["endpoint"], "192.168.31.110:35443")
        self.assertEqual(parsed[0]["serial"], "24ef9365")
        self.assertEqual(parsed[0]["given_name"], "Xiaomi 14")
        self.assertEqual(parsed[0]["model"], "23127PN0CC")

        with tempfile.TemporaryDirectory(prefix="wrist_mdns_", dir="/tmp") as td:
            st_path = Path(td) / "sideload_state.json"
            auto_sideload_watch.record_adb_endpoint_profile(
                st_path, endpoint="192.168.31.110:32801", adb_serial="24ef9365", given_name="Xiaomi 14"
            )
            connected_ep = ""

            def _mock_adb(_bin: str, _ser: str, args: list[str], *, timeout: int = 20) -> subprocess.CompletedProcess[str]:
                nonlocal connected_ep
                if args == ["devices", "-l"]:
                    if connected_ep == "192.168.31.110:35443":
                        return subprocess.CompletedProcess(
                            args, 0, stdout="List of devices attached\n192.168.31.110:35443 device model:23127PN0CC\n", stderr=""
                        )
                    return subprocess.CompletedProcess(args, 0, stdout="List of devices attached\n", stderr="")
                if args[0] == "connect":
                    if args[1] == "192.168.31.110:35443":
                        connected_ep = args[1]
                    return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
                return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

            attached, meta = auto_sideload_watch.ensure_wireless_adb_connected(
                _mock_adb,
                "adb",
                state_path=st_path,
                auto_discover=True,
                discover_fn=lambda: parsed,
            )
            self.assertEqual(len(attached), 1)
            self.assertTrue(meta["auto_reconnected"])
            self.assertEqual(meta["method"], "lan_mdns_srv")
            self.assertEqual(meta["endpoint"], "192.168.31.110:35443")
            saved = auto_sideload_watch.load_sideload_state(st_path)
            self.assertEqual(saved["last_adb_endpoint"], "192.168.31.110:35443")
            self.assertEqual(saved["paired_adb_serial"], "24ef9365")

    def test_pad_stale_companion_sanitization_and_job_spam_orb_filtering(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wrist_fresh_", dir="/tmp") as td:
            root = Path(td)
            fx = self._setup_fixture(root)
            now = datetime(2026, 12, 17, 12, 58, 0, tzinfo=CST)
            now_ts = int(now.timestamp())
            today_str = now.strftime("%Y-%m-%d")

            # 1. Simulate yesterday's expired wrist_express ("晚饭到啦：酸菜肉丝鸡蛋烫饭…") lingering in pad_state
            fx["pad_state_path"].write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "companion_line": "晚饭到啦：酸菜肉丝鸡蛋烫饭…",
                        "expression": {
                            "text": "晚饭到啦：酸菜肉丝鸡蛋烫饭，下楼取餐～",
                            "mood": "happy",
                            "created_ts": now_ts - 63000,
                            "expires_ts": now_ts - 57600,
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            cleaned = wrist_uds_bridge.sanitize_pad_payload(
                {
                    "schema_version": 2,
                    "server_ts": now_ts,
                    "companion_line": "晚饭到啦：酸菜肉丝鸡蛋烫饭…",
                    "expression": None,
                    "proposal": None,
                    "quick_slots": [],
                },
                fx["pad_state_path"],
                now_dt=now,
            )
            self.assertEqual(cleaned["companion_line"], "在陪着你呀")

            # Active unexpired expression must NEVER be overwritten
            active_pad = wrist_uds_bridge.sanitize_pad_payload(
                {
                    "schema_version": 2,
                    "server_ts": now_ts,
                    "companion_line": "午饭外卖到啦…",
                    "expression": {"text": "午饭外卖到啦，趁热吃～", "mood": "happy", "expires_ts": now_ts + 1800},
                    "proposal": None,
                    "quick_slots": [],
                },
                fx["pad_state_path"],
                now_dt=now,
            )
            self.assertEqual(active_pad["companion_line"], "午饭外卖到啦…")

            # 2. Verify live sky word ("实时 阴 1.2°C" vs title "今日有雾") + job spam / log-silenced orb filtering
            events = [
                {
                    "id": "e5523",
                    "source": "phone.job",
                    "at": "2026-12-17T11:14:04+08:00",
                    "title": "实习僧 · 为你量身选择了20个超适合的职位",
                    "text": "大厂、高薪、高反馈率的职位一网打尽！",
                },
                {
                    "id": "e5524",
                    "source": "phone.job",
                    "at": "2026-12-17T11:20:00+08:00",
                    "title": "BOSS直聘 · 收到某平台活动推送",
                    "text": "平台一般推广文案",
                },
                {
                    "id": "e5525",
                    "source": "phone.job",
                    "at": "2026-12-17T11:30:00+08:00",
                    "title": "BOSS直聘 · 周经理回复了你",
                    "text": "同学你好，请问下午方便约个技术一面吗？",
                },
                {
                    "id": "e5527",
                    "source": "ambient-today",
                    "at": "2026-12-17T12:38:09+08:00",
                    "title": "合肥今日有雾 -4°C～3°C（气温平稳）｜周四午间",
                    "text": "实时 阴 1.2°C；今日降水概率 0%；明日小雪 0°C～3°C。",
                },
            ]
            (fx["watch_dir"] / "events" / f"{today_str}.jsonl").write_text(
                "\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n",
                encoding="utf-8",
            )
            (fx["watch_dir"] / "log" / f"{today_str}.md").write_text(
                "- 11:21 #e5524 [phone.job] BOSS直聘 · 收到某平台活动推送 → log｜推广噪音（deepseek-flash）\n"
                "- 11:31 #e5525 [phone.job] BOSS直聘 · 周经理回复了你 → wake｜HR 真人约面（deepseek-flash）\n",
                encoding="utf-8",
            )
            world = wrist_world_engine.build_world_payload(
                watch_dir=fx["watch_dir"],
                mi_health_db=fx["mi_health_db"],
                world_state_path=fx["world_state_path"],
                now=now,
            )
            self.assertIn("阴 1°C", world["environment"]["badge"])
            self.assertIn("阴冷", world["activity"]["whisper"])
            orb_ids = [o["id"] for o in world["orbs"]]
            self.assertNotIn("e5523", orb_ids)
            self.assertNotIn("e5524", orb_ids)
            self.assertIn("e5525", orb_ids)


if __name__ == "__main__":
    unittest.main()
