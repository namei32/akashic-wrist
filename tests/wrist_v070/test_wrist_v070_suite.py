"""Akashic Wrist v0.7.0 数据驱动端云功能自动化测试套件。

兼容 `pytest -v`、`python -m unittest -v` 及 `run_suite.py` 直接运行。
所有用例从 `datasets/*.jsonl` 动态加载，并在隔离临时目录中针对真实 `wrist@local v0.7.0` 源码执行，
不触碰生产数据目录、不重启 `akashic-core`、不含真实密钥。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.header import decode_header
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from typing import Any

# ---------------------------------------------------------------------------
# 运行时源码路径自动解析（支持环境变量覆写）
# ---------------------------------------------------------------------------

SUITE_DIR = Path(__file__).resolve().parent
DATASETS_DIR = SUITE_DIR / "datasets"


def _resolve_import_paths() -> None:
    wrist_parent = os.environ.get("WRIST_PLUGIN_PARENT")
    if not wrist_parent:
        cand = Path("/home/namei/.akashic/workspace/plugin-src")
        if (cand / "wrist" / "plugin.py").exists():
            wrist_parent = str(cand)
    if wrist_parent and wrist_parent not in sys.path:
        sys.path.insert(0, wrist_parent)

    runtime_root = os.environ.get("AKASHIC_RUNTIME_ROOT")
    if not runtime_root:
        rs_base = Path("/var/lib/akashic-native-release/runtime-sources")
        if rs_base.is_dir():
            cands = sorted(
                (p for p in rs_base.iterdir() if (p / "agent").is_dir() and (p / "plugins").is_dir()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if cands:
                runtime_root = str(cands[0])
        if not runtime_root:
            fallback = Path("/home/namei/akashic")
            if (fallback / "agent").is_dir() and (fallback / "plugins").is_dir():
                runtime_root = str(fallback)
    if runtime_root and runtime_root not in sys.path:
        sys.path.insert(0, runtime_root)


_resolve_import_paths()

import httpx  # noqa: E402

import wrist.ntfy_client as wrist_ntfy  # noqa: E402
import wrist.plugin as wrist_plugin  # noqa: E402
import wrist.server as wrist_server  # noqa: E402
import wrist.state as wrist_state  # noqa: E402
from wrist.ntfy_client import NtfyUdsClient, _encode_header_utf8  # noqa: E402
from wrist.plugin import (  # noqa: E402
    PROGRAMMATIC,
    TOOLS,
    USER_INFORMATION_READ,
    WATCH_EVENTS,
    WRIST_CONTROL,
    _is_retryable_model_failure,
)
from wrist.server import create_wrist_app, start_wrist_listener  # noqa: E402
from wrist.state import (  # noqa: E402
    CST,
    MAX_PROJECTION_BYTES,
    PadStateStore,
    distill_copy,
    ensure_token_file,
    verify_bearer_token,
)

TEST_BEARER_TOKEN = "test-wrist-token-0123456789abcdef0123456789abcdef"


def load_jsonl(filename: str) -> list[dict[str, Any]]:
    path = DATASETS_DIR / filename
    cases: list[dict[str, Any]] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict) or "id" not in obj:
            raise ValueError(f"Invalid dataset row at {path}:{lineno}")
        cases.append(obj)
    return cases


def _decode_rfc2047(raw_value: str) -> str:
    parts = decode_header(raw_value)
    out: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(chunk)
    return "".join(out)


# ---------------------------------------------------------------------------
# 可控时钟、Mock UDS ntfy 服务器与真实 apply() 隔离测试底座
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, iso_ts: str) -> None:
        self.current = datetime.fromisoformat(iso_ts).astimezone(CST)

    def now_cst(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> datetime:
        self.current = self.current + timedelta(seconds=seconds)
        return self.current

    def timestamp(self) -> float:
        return self.current.timestamp()


@dataclass
class RecordedNtfyRequest:
    request_line: str
    headers: dict[str, str]
    decoded_title: str
    body: str


class MockNtfyUdsServer:
    """真实监听临时 Unix Domain Socket 的测试用 ntfy 服务器。"""

    def __init__(self, socket_path: Path, mode: str = "ok") -> None:
        self.socket_path = socket_path
        self.mode = mode
        self.requests: list[RecordedNtfyRequest] = []
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> None:
        if self.socket_path.exists():
            self.socket_path.unlink()
        self._server = await asyncio.start_unix_server(self._handle, path=str(self.socket_path))

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        if self.socket_path.exists():
            self.socket_path.unlink(missing_ok=True)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await reader.read(65536)
            if raw:
                head_bytes, _, body_bytes = raw.partition(b"\r\n\r\n")
                head_lines = head_bytes.decode("ascii", errors="replace").split("\r\n")
                req_line = head_lines[0] if head_lines else ""
                hdrs: dict[str, str] = {}
                for line in head_lines[1:]:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        hdrs[k.strip().lower()] = v.strip()
                self.requests.append(
                    RecordedNtfyRequest(
                        request_line=req_line,
                        headers=hdrs,
                        decoded_title=_decode_rfc2047(hdrs.get("x-title", "")),
                        body=body_bytes.decode("utf-8", errors="replace"),
                    )
                )

            if self.mode == "ok":
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
                await writer.drain()
            elif self.mode == "http_500":
                writer.write(b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 3\r\nConnection: close\r\n\r\nerr")
                await writer.drain()
            elif self.mode == "empty":
                pass
            elif self.mode == "timeout":
                await asyncio.sleep(0.7)
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass


class FakeWatchEvents:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def emit(
        self,
        source: str,
        *,
        title: str = "",
        text: str = "",
        url: str = "",
        at: datetime | None = None,
        state: bool = False,
        key: str = "",
    ) -> str:
        self.events.append(
            {
                "source": source,
                "title": title,
                "text": text,
                "url": url,
                "at": at,
                "state": state,
                "key": key,
            }
        )
        return f"ev_{len(self.events)}"


class FakeInfoRead:
    def __init__(self, clock: FakeClock, providers: dict[str, Any] | None = None) -> None:
        self._clock = clock
        self._providers = providers or {}
        self.queries: list[tuple[str, str, dict[str, Any]]] = []
        self._base_ts = clock.timestamp()

    async def query(
        self,
        provider: str,
        query: str,
        arguments: Mapping[str, object],
    ) -> Mapping[str, object]:
        self.queries.append((provider, query, dict(arguments)))
        spec = self._providers.get(provider)
        if spec is None:
            return {"error": f"provider_not_found:{provider}"}
        if isinstance(spec, dict) and spec.get("raise"):
            raise RuntimeError(f"injected:{spec['raise']}")
        if isinstance(spec, dict) and spec.get("sleep_sec"):
            await asyncio.sleep(float(spec["sleep_sec"]))
            return {"events": []}
        if isinstance(spec, dict) and spec.get("error"):
            return {"error": str(spec["error"])}

        def _materialize_events(raw_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            for ev in raw_events:
                item = dict(ev)
                if "ts_offset_sec" in item:
                    off = float(item.pop("ts_offset_sec"))
                    item["ts_ms"] = int((self._base_ts + off) * 1000)
                out.append(item)
            return out

        if "result" in spec and isinstance(spec["result"], dict):
            inner = dict(spec["result"])
            if isinstance(inner.get("events"), list):
                inner["events"] = _materialize_events(inner["events"])
            return {"result": inner}
        res = dict(spec)
        if isinstance(res.get("events"), list):
            res["events"] = _materialize_events(res["events"])
        return res


class FakeProgrammatic:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    async def call(self, method: str, params: Any) -> dict[str, Any]:
        self.calls.append((method, params))
        if method == "programmatic/message/result":
            return {"status": "completed"}
        return {"ok": True}


class FakeToolsRegistry:
    def __init__(self) -> None:
        self.group: dict[str, Any] | None = None
        self.tools: dict[str, dict[str, Any]] = {}

    async def declare_group(self, ctx: Any, *, description: str, icon: str) -> None:
        _ = ctx
        self.group = {"description": description, "icon": icon}

    async def register(
        self,
        ctx: Any,
        *,
        name: str,
        description: str,
        parameters: dict[str, Any],
        open: Callable[[Mapping[str, object]], Any],
        parallel: bool = False,
    ) -> None:
        _ = ctx
        self.tools[name] = {
            "description": description,
            "parameters": parameters,
            "open": open,
            "parallel": parallel,
        }

    async def prepare(self, tool_name: str, arguments: Mapping[str, object]) -> Any:
        async with self.tools[tool_name]["open"]({}) as tool:
            return await tool.prepare(arguments)

    async def invoke_json(self, tool_name: str, arguments: Mapping[str, object]) -> dict[str, Any]:
        async with self.tools[tool_name]["open"]({}) as tool:
            prep = await tool.prepare(arguments)
            if isinstance(prep, str):
                raise AssertionError(f"Tool {tool_name} prepare failed unexpectedly: {prep}")
            res = await tool.invoke("test-call-key", prep)
            assert res.outcome == "success", f"Unexpected tool result outcome: {res}"
            return json.loads(str(res.parts[0].value))


class _FakeRuntime:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace


class FakeChildContext:
    def __init__(self, services: dict[Any, Any], cleanups: list[Callable[[], Any]]) -> None:
        self._services = services
        self._cleanups = cleanups

    def require(self, key: Any) -> Any:
        return self._services[key]

    @asynccontextmanager
    async def runtime_scope(self):
        yield

    async def effect(self, factory: Callable[[], Any], *, label: str = "") -> None:
        _ = label
        cleanup = factory()
        if cleanup is not None:
            self._cleanups.append(cleanup)


class FakePluginContext:
    """满足 `wrist.plugin.apply(ctx)` 全部协议的轻量隔离上下文。"""

    def __init__(
        self,
        *,
        data_root: Path,
        workspace: Path,
        tools: FakeToolsRegistry,
        watch_events: FakeWatchEvents | None,
        info_read: FakeInfoRead | None,
        programmatic: FakeProgrammatic | None,
    ) -> None:
        self.data_root = data_root
        self.runtime = _FakeRuntime(workspace)
        self._tools = tools
        self._services: dict[Any, Any] = {TOOLS: tools}
        if watch_events is not None:
            self._services[WATCH_EVENTS] = watch_events
        if info_read is not None:
            self._services[USER_INFORMATION_READ] = info_read
        if programmatic is not None:
            self._services[PROGRAMMATIC] = programmatic
        self.provided: dict[Any, Any] = {}
        self.cleanups: list[Callable[[], Any]] = []
        self.spawned: list[asyncio.Task[Any]] = []

    def require(self, key: Any) -> Any:
        return self._services[key]

    async def inject(self, keys: tuple[Any, ...], callback: Callable[[Any], Awaitable[None]], *, name: str = "") -> None:
        _ = name
        if all(k in self._services for k in keys):
            child = FakeChildContext(self._services, self.cleanups)
            await callback(child)

    async def provide(self, key: Any, impl: Any) -> None:
        self.provided[key] = impl

    async def effect(self, factory: Callable[[], Any], *, label: str = "") -> None:
        _ = label
        cleanup = factory()
        if cleanup is not None:
            self.cleanups.append(cleanup)

    async def spawn(self, coro: Any, *, name: str = "") -> asyncio.Task[Any]:
        task = asyncio.create_task(coro, name=name)
        self.spawned.append(task)
        return task

    async def close(self) -> None:
        for task in self.spawned:
            task.cancel()
        if self.spawned:
            await asyncio.gather(*self.spawned, return_exceptions=True)
        for cleanup in reversed(self.cleanups):
            res = cleanup()
            if asyncio.iscoroutine(res):
                await res


class WristPluginHarness:
    """运行真实 `wrist.plugin.apply()` 并暴露工具、HTTP ASGI 应用、真实 UDS ntfy 与可控时钟。"""

    def __init__(self, setup: dict[str, Any]) -> None:
        self.setup = setup
        self.clock = FakeClock(setup.get("now_iso", "2026-12-15T14:00:00+08:00"))
        self._tmp = tempfile.TemporaryDirectory(prefix="wrist_")
        self.root = Path(self._tmp.name)
        self.data_root = self.root / "data"
        self.workspace = self.root / "ws"
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.workspace.mkdir(parents=True, exist_ok=True)

        self.ntfy_sock = self.root / "ntfy.sock"
        self.ntfy_server: MockNtfyUdsServer | None = None
        self.tools = FakeToolsRegistry()
        self.watch_events = FakeWatchEvents()
        self.info_read = FakeInfoRead(self.clock, setup.get("phone_providers"))
        self.programmatic = FakeProgrammatic()

        self.ctx: FakePluginContext | None = None
        self.store: PadStateStore | None = None
        self.read_token: Callable[[], str] | None = None
        self.dispatch_goal: Callable[..., Awaitable[bool]] | None = None
        self.emit_feedback: Callable[..., Awaitable[bool]] | None = None
        self.app: Any = None
        self.http_client: httpx.AsyncClient | None = None
        self._orig_state_now: Any = None
        self._orig_server_now: Any = None
        self._orig_plugin_now: Any = None
        self._orig_start_listener: Any = None
        self._orig_phone_timeout: float = 1.5

    async def __aenter__(self) -> WristPluginHarness:
        # 1. Patch clock & phone timeout
        self._orig_state_now = wrist_state.now_cst
        self._orig_server_now = wrist_server.now_cst
        self._orig_plugin_now = wrist_plugin.now_cst
        self._orig_start_listener = wrist_plugin.start_wrist_listener
        self._orig_phone_timeout = wrist_plugin.PHONE_SCREEN_QUERY_TIMEOUT_SECONDS

        wrist_state.now_cst = self.clock.now_cst
        wrist_server.now_cst = self.clock.now_cst
        wrist_plugin.now_cst = self.clock.now_cst
        wrist_plugin.PHONE_SCREEN_QUERY_TIMEOUT_SECONDS = 0.08

        # 2. Prepare ntfy mock UDS server & ntfy_config.json
        ntfy_mode = str(self.setup.get("ntfy_config", "enabled"))
        if ntfy_mode in ("enabled", "http_500", "timeout", "empty"):
            srv_mode = "ok" if ntfy_mode == "enabled" else ntfy_mode
            self.ntfy_server = MockNtfyUdsServer(self.ntfy_sock, mode=srv_mode)
            await self.ntfy_server.start()
            self._write_ntfy_config(enabled=True, socket_path=str(self.ntfy_sock), token="tk_synthetic_test")
        elif ntfy_mode == "disabled":
            self._write_ntfy_config(enabled=False, socket_path=str(self.ntfy_sock), token="tk_synthetic_test")
        elif ntfy_mode == "incomplete":
            self._write_ntfy_config(enabled=True, socket_path=str(self.ntfy_sock), token="")
        elif ntfy_mode == "socket_missing":
            self._write_ntfy_config(enabled=True, socket_path=str(self.root / "missing.sock"), token="tk_synthetic_test")
        elif ntfy_mode == "missing":
            pass

        # 3. Prepare wrist_config.json
        if isinstance(self.setup.get("wrist_config"), dict):
            (self.data_root / "wrist_config.json").write_text(
                json.dumps(self.setup["wrist_config"], ensure_ascii=False),
                encoding="utf-8",
            )

        # 4. Prepare legacy sprite_state.json or pre-populated wrist_pad_state.json
        if isinstance(self.setup.get("legacy_sprite_state"), dict):
            leg = dict(self.setup["legacy_sprite_state"])
            now_ts = self.clock.timestamp()
            if "dnd_until_offset_sec" in leg:
                leg["dnd_until_ts"] = now_ts + float(leg.pop("dnd_until_offset_sec"))
            if "stretch_snooze_offset_sec" in leg:
                leg["stretch_snooze_until_ts"] = now_ts + float(leg.pop("stretch_snooze_offset_sec"))
            (self.data_root / "sprite_state.json").write_text(
                json.dumps(leg, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        else:
            pre_state: dict[str, Any] = {}
            now_ts = self.clock.timestamp()
            if "dnd_until_offset_sec" in self.setup:
                pre_state["dnd_until_ts"] = now_ts + float(self.setup["dnd_until_offset_sec"])
            if "stretch_snooze_offset_sec" in self.setup:
                pre_state["stretch_snooze_until_ts"] = now_ts + float(self.setup["stretch_snooze_offset_sec"])
            if isinstance(self.setup.get("pre_notified"), list):
                pre_state["notified_ids"] = {
                    str(item["reminder_id"]): now_ts - float(item["age_sec"])
                    for item in self.setup["pre_notified"]
                }
            if pre_state:
                (self.data_root / "wrist_pad_state.json").write_text(
                    json.dumps(pre_state, ensure_ascii=False),
                    encoding="utf-8",
                )

        # 5. Capture start_wrist_listener arguments from real apply()
        captured: dict[str, Any] = {}

        async def _capture_listener(
            ctx: Any,
            socket_path: Path,
            store: PadStateStore,
            token_provider: Callable[[], str],
            *,
            dispatch_goal: Callable[..., Awaitable[bool]],
            emit_feedback: Callable[..., Awaitable[bool]] | None = None,
        ) -> None:
            _ = ctx, socket_path
            captured["store"] = store
            captured["token_provider"] = token_provider
            captured["dispatch_goal"] = dispatch_goal
            captured["emit_feedback"] = emit_feedback

        wrist_plugin.start_wrist_listener = _capture_listener

        attach_info = bool(self.setup.get("attach_info_read", True))
        self.ctx = FakePluginContext(
            data_root=self.data_root,
            workspace=self.workspace,
            tools=self.tools,
            watch_events=self.watch_events,
            info_read=self.info_read if attach_info else None,
            programmatic=self.programmatic,
        )
        await wrist_plugin.apply(self.ctx)

        self.store = captured["store"]
        self.read_token = captured["token_provider"]
        self.dispatch_goal = captured["dispatch_goal"]
        self.emit_feedback = captured["emit_feedback"]
        self.app = create_wrist_app(
            self.store,
            self.read_token,
            dispatch_goal=self.dispatch_goal,
            emit_feedback=self.emit_feedback,
        )
        self.http_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://wrist.local",
        )
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        _ = exc_type, exc, tb
        try:
            if self.http_client is not None:
                await self.http_client.aclose()
            if self.ctx is not None:
                await self.ctx.close()
            if self.ntfy_server is not None:
                await self.ntfy_server.close()
        finally:
            wrist_state.now_cst = self._orig_state_now
            wrist_server.now_cst = self._orig_server_now
            wrist_plugin.now_cst = self._orig_plugin_now
            wrist_plugin.start_wrist_listener = self._orig_start_listener
            wrist_plugin.PHONE_SCREEN_QUERY_TIMEOUT_SECONDS = self._orig_phone_timeout
            self._tmp.cleanup()

    def _write_ntfy_config(self, *, enabled: bool, socket_path: str, token: str) -> None:
        cfg_path = self.data_root / "ntfy_config.json"
        cfg_path.write_text(
            json.dumps(
                {
                    "enabled": enabled,
                    "socket_path": socket_path,
                    "topic": "chiu-test-topic",
                    "token": token,
                    "title_prefix": "啾啾",
                    "timeout_seconds": 0.5,
                }
            ),
            encoding="utf-8",
        )

    def set_ntfy_mode(self, mode: str) -> None:
        if self.ntfy_server is not None:
            self.ntfy_server.mode = "ok" if mode == "enabled" else mode

    @property
    def ntfy_requests(self) -> list[RecordedNtfyRequest]:
        return self.ntfy_server.requests if self.ntfy_server is not None else []

    @property
    def auth_headers(self) -> dict[str, str]:
        assert self.read_token is not None
        return {"Authorization": f"Bearer {self.read_token()}"}


# ---------------------------------------------------------------------------
# Dataset 1: 文案蒸馏测试集
# ---------------------------------------------------------------------------


class Test01CopyDistillation(unittest.IsolatedAsyncioTestCase):
    pass


def _make_copy_distillation_test(case: dict[str, Any]) -> Callable[[unittest.IsolatedAsyncioTestCase], Awaitable[None]]:
    async def _test(self: unittest.IsolatedAsyncioTestCase) -> None:
        inp = case["input"]
        exp = case["expected"]
        title, summary, use_prefix = distill_copy(inp["title"], inp["summary"], inp["category"])
        self.assertEqual(title, exp["title"], msg=f"[{case['id']}] title mismatch")
        self.assertEqual(summary, exp["summary"], msg=f"[{case['id']}] summary mismatch")
        self.assertEqual(use_prefix, exp["use_prefix"], msg=f"[{case['id']}] use_prefix mismatch")
        max_title = 16 if inp["category"] == "credential" else 12
        self.assertLessEqual(len(title), max_title, msg=f"[{case['id']}] title exceeded {max_title}")
        self.assertLessEqual(len(summary), 36, msg=f"[{case['id']}] summary exceeded 36")

    _test.__doc__ = f"{case['id']}: {case['description']}"
    return _test


for _c in load_jsonl("01_copy_distillation.jsonl"):
    setattr(Test01CopyDistillation, f"test_{_c['id']}", _make_copy_distillation_test(_c))


# ---------------------------------------------------------------------------
# Dataset 2: 五道确定性通知闸门 + WRIST_CONTROL.nudge_posture
# ---------------------------------------------------------------------------


class Test02NotificationGates(unittest.IsolatedAsyncioTestCase):
    pass


def _make_notification_gate_test(case: dict[str, Any]) -> Callable[[unittest.IsolatedAsyncioTestCase], Awaitable[None]]:
    async def _test(self: unittest.IsolatedAsyncioTestCase) -> None:
        async with WristPluginHarness(case.get("setup", {})) as h:
            assert h.store is not None
            assert h.ctx is not None
            wrist_ctrl = h.ctx.provided[WRIST_CONTROL]

            for step_idx, step in enumerate(case["steps"]):
                if step.get("time_advance_sec"):
                    h.clock.advance(float(step["time_advance_sec"]))
                if step.get("ntfy_override"):
                    h.set_ntfy_mode(str(step["ntfy_override"]))

                action = step["action"]
                args = step["args"]
                exp = step["expect"]

                if action == "deliver":
                    res = await h.tools.invoke_json("wrist_notify", args)
                    status = res["notify_status"]
                    detail = res["notify_detail"]
                    clean_title = res["distilled_title"]
                    clean_summary = res["distilled_summary"]
                    rid = res["reminder_id"]
                elif action == "nudge_posture":
                    status = await wrist_ctrl.nudge_posture(**args)
                    detail = ""
                    clean_title = ""
                    clean_summary = ""
                    rid = ""
                else:
                    raise ValueError(f"Unsupported action: {action}")

                ctx_msg = f"[{case['id']} step {step_idx}]"
                if "status" in exp:
                    self.assertEqual(status, exp["status"], msg=f"{ctx_msg} status mismatch")
                if "detail" in exp:
                    self.assertEqual(detail, exp["detail"], msg=f"{ctx_msg} detail mismatch")
                if "clean_title" in exp:
                    self.assertEqual(clean_title, exp["clean_title"], msg=f"{ctx_msg} clean_title mismatch")
                if "clean_summary" in exp:
                    self.assertEqual(clean_summary, exp["clean_summary"], msg=f"{ctx_msg} clean_summary mismatch")
                if "ntfy_calls" in exp:
                    self.assertEqual(len(h.ntfy_requests), exp["ntfy_calls"], msg=f"{ctx_msg} ntfy_calls mismatch")
                if "phone_queries" in exp:
                    self.assertEqual(len(h.info_read.queries), exp["phone_queries"], msg=f"{ctx_msg} phone_queries mismatch")
                if "last_ntfy_title_contains" in exp:
                    self.assertTrue(h.ntfy_requests, msg=f"{ctx_msg} expected ntfy request")
                    self.assertIn(exp["last_ntfy_title_contains"], h.ntfy_requests[-1].decoded_title, msg=ctx_msg)
                if "last_ntfy_title_exact" in exp:
                    self.assertTrue(h.ntfy_requests, msg=f"{ctx_msg} expected ntfy request")
                    self.assertEqual(h.ntfy_requests[-1].decoded_title, exp["last_ntfy_title_exact"], msg=ctx_msg)
                if "notified_recorded" in exp and rid:
                    notified_map = h.store._state.get("notified_ids", {})
                    self.assertEqual(rid in notified_map, bool(exp["notified_recorded"]), msg=f"{ctx_msg} notified_recorded mismatch")

    _test.__doc__ = f"{case['id']}: {case['description']}"
    return _test


for _c in load_jsonl("02_notification_gates.jsonl"):
    setattr(Test02NotificationGates, f"test_{_c['id']}", _make_notification_gate_test(_c))


# ---------------------------------------------------------------------------
# Dataset 3: 5 个工具行为、/pad < 1KiB 投影安全、/sprite 兼容与旧态迁移
# ---------------------------------------------------------------------------


class Test03PadAndTools(unittest.IsolatedAsyncioTestCase):
    pass


def _assert_pad_expectations(
    tc: unittest.IsolatedAsyncioTestCase,
    pad: dict[str, Any],
    raw_bytes: bytes,
    exp: dict[str, Any],
    ctx_msg: str,
) -> None:
    compact_bytes = json.dumps(pad, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tc.assertLess(len(compact_bytes), MAX_PROJECTION_BYTES, msg=f"{ctx_msg} /pad exceeded 1 KiB: {len(compact_bytes)}")
    raw_text = raw_bytes.decode("utf-8")
    tc.assertNotIn("action_goal", raw_text, msg=f"{ctx_msg} /pad leaked action_goal!")

    if "companion_line" in exp:
        tc.assertEqual(pad["companion_line"], exp["companion_line"], msg=ctx_msg)
    if "companion_line_max_len" in exp:
        tc.assertLessEqual(len(pad["companion_line"]), exp["companion_line_max_len"], msg=ctx_msg)
    if "companion_line_endswith" in exp:
        tc.assertTrue(pad["companion_line"].endswith(exp["companion_line_endswith"]), msg=ctx_msg)
    if exp.get("expression_is_none"):
        tc.assertIsNone(pad["expression"], msg=ctx_msg)
    if "expression_mood" in exp:
        tc.assertIsNotNone(pad["expression"], msg=ctx_msg)
        tc.assertEqual(pad["expression"]["mood"], exp["expression_mood"], msg=ctx_msg)
    if "expression_text" in exp:
        tc.assertIsNotNone(pad["expression"], msg=ctx_msg)
        tc.assertEqual(pad["expression"]["text"], exp["expression_text"], msg=ctx_msg)
    if "expression_text_max_len" in exp:
        tc.assertIsNotNone(pad["expression"], msg=ctx_msg)
        tc.assertLessEqual(len(pad["expression"]["text"]), exp["expression_text_max_len"], msg=ctx_msg)
    if "expression_text_endswith" in exp:
        tc.assertTrue(pad["expression"]["text"].endswith(exp["expression_text_endswith"]), msg=ctx_msg)
    if "quick_slots_count" in exp:
        tc.assertEqual(len(pad["quick_slots"]), exp["quick_slots_count"], msg=ctx_msg)
    if "slot_0_label" in exp:
        tc.assertEqual(pad["quick_slots"][0]["label"], exp["slot_0_label"], msg=ctx_msg)
    if "slot_0_confirm" in exp:
        tc.assertEqual(pad["quick_slots"][0]["confirm"], exp["slot_0_confirm"], msg=ctx_msg)
    if "slot_1_label" in exp:
        tc.assertEqual(pad["quick_slots"][1]["label"], exp["slot_1_label"], msg=ctx_msg)
    if "slot_1_confirm" in exp:
        tc.assertEqual(pad["quick_slots"][1]["confirm"], exp["slot_1_confirm"], msg=ctx_msg)
    if exp.get("proposal_is_none"):
        tc.assertIsNone(pad["proposal"], msg=ctx_msg)
    if "proposal_id" in exp:
        tc.assertIsNotNone(pad["proposal"], msg=ctx_msg)
        tc.assertEqual(pad["proposal"]["proposal_id"], exp["proposal_id"], msg=ctx_msg)
    if "proposal_mood" in exp:
        tc.assertEqual(pad["proposal"]["mood"], exp["proposal_mood"], msg=ctx_msg)
    if "proposal_title_max_len" in exp:
        tc.assertLessEqual(len(pad["proposal"]["title"]), exp["proposal_title_max_len"], msg=ctx_msg)
    if "proposal_summary_max_len" in exp:
        tc.assertLessEqual(len(pad["proposal"]["summary"]), exp["proposal_summary_max_len"], msg=ctx_msg)
    if "proposal_approve_max_len" in exp:
        tc.assertLessEqual(len(pad["proposal"]["approve_label"]), exp["proposal_approve_max_len"], msg=ctx_msg)
    if "proposal_reject_max_len" in exp:
        tc.assertLessEqual(len(pad["proposal"]["reject_label"]), exp["proposal_reject_max_len"], msg=ctx_msg)
    if "max_utf8_bytes" in exp:
        tc.assertLessEqual(len(compact_bytes), exp["max_utf8_bytes"], msg=ctx_msg)
    for forbidden in exp.get("forbid_substrings", []):
        tc.assertNotIn(forbidden, raw_text, msg=f"{ctx_msg} forbidden substring leaked: {forbidden}")


def _make_pad_and_tools_test(case: dict[str, Any]) -> Callable[[unittest.IsolatedAsyncioTestCase], Awaitable[None]]:
    async def _test(self: unittest.IsolatedAsyncioTestCase) -> None:
        async with WristPluginHarness(case.get("setup", {})) as h:
            assert h.store is not None
            assert h.http_client is not None
            legacy_path = h.data_root / "sprite_state.json"
            legacy_before = legacy_path.read_bytes() if legacy_path.exists() else None

            for step_idx, step in enumerate(case["steps"]):
                ctx_msg = f"[{case['id']} step {step_idx}]"
                if step.get("time_advance_sec"):
                    h.clock.advance(float(step["time_advance_sec"]))

                exp = step.get("expect", {})

                if "tool" in step:
                    res = await h.tools.invoke_json(step["tool"], step["args"])
                    for field in ("ok", "proposed", "notify_status", "distilled_title", "distilled_summary"):
                        if field in exp:
                            self.assertEqual(res.get(field), exp[field], msg=f"{ctx_msg} {field} mismatch")
                    if exp.get("expression_is_none"):
                        self.assertIsNone(res.get("expression"), msg=ctx_msg)
                    if "ntfy_calls" in exp:
                        self.assertEqual(len(h.ntfy_requests), exp["ntfy_calls"], msg=ctx_msg)
                    if "last_ntfy_priority" in exp:
                        self.assertEqual(h.ntfy_requests[-1].headers.get("x-priority"), exp["last_ntfy_priority"], msg=ctx_msg)

                if step.get("sweep_expired"):
                    swept = await h.store.sweep_expired_proposal()
                    if exp.get("swept_is_none"):
                        self.assertIsNone(swept, msg=ctx_msg)

                if step.get("check_pad") or "pad" in exp:
                    r_pad = await h.http_client.get("/pad", headers=h.auth_headers)
                    self.assertEqual(r_pad.status_code, 200, msg=ctx_msg)
                    _assert_pad_expectations(self, r_pad.json(), r_pad.content, exp.get("pad", {}), ctx_msg)

                if step.get("check_sprite"):
                    r_sp = await h.http_client.get("/sprite", headers=h.auth_headers)
                    self.assertEqual(r_sp.status_code, 200, msg=ctx_msg)
                    sp = r_sp.json()
                    for k, v in exp.get("sprite", {}).items():
                        self.assertEqual(sp.get(k), v, msg=f"{ctx_msg} /sprite {k} mismatch")

                if step.get("check_legacy_migration"):
                    self.assertEqual(await h.store.is_stretch_snoozed(), exp["stretch_snoozed"], msg=ctx_msg)
                    r1 = await h.tools.invoke_json(
                        "wrist_notify",
                        {"title": "测试", "summary": "DND继承", "reminder_id": "legacy_rem_1"},
                    )
                    self.assertEqual(r1["notify_status"], exp["dnd_status"], msg=ctx_msg)
                    h.clock.advance(400)
                    r2 = await h.tools.invoke_json(
                        "wrist_notify",
                        {"title": "测试", "summary": "去重继承", "reminder_id": "legacy_rem_1"},
                    )
                    self.assertEqual(r2["notify_status"], exp["dedup_after_dnd_status"], msg=ctx_msg)
                    if exp.get("legacy_file_unchanged"):
                        self.assertEqual(legacy_path.read_bytes(), legacy_before, msg=f"{ctx_msg} legacy file modified!")

    _test.__doc__ = f"{case['id']}: {case['description']}"
    return _test


for _c in load_jsonl("03_pad_and_tools.jsonl"):
    setattr(Test03PadAndTools, f"test_{_c['id']}", _make_pad_and_tools_test(_c))


# ---------------------------------------------------------------------------
# Dataset 4: /decide HTTP 鉴权、校验、幂等、冷却、超时扫描、持久化与派发契约
# ---------------------------------------------------------------------------


class Test04DecideIdempotencyAndFeedback(unittest.IsolatedAsyncioTestCase):
    pass


def _make_decide_test(case: dict[str, Any]) -> Callable[[unittest.IsolatedAsyncioTestCase], Awaitable[None]]:
    async def _test(self: unittest.IsolatedAsyncioTestCase) -> None:
        setup = case.get("setup", {})

        # Special full-plugin programmatic dispatch contract case
        if any(s.get("check_programmatic_dispatch") for s in case["steps"]):
            async with WristPluginHarness(setup) as h:
                assert h.dispatch_goal is not None
                for step in case["steps"]:
                    exp = step["expect"]
                    ok = await h.dispatch_goal("proposal", step["target_id"], step["title"], step["action_goal"])
                    self.assertTrue(ok)
                    admit_calls = [(m, p) for m, p in h.programmatic.calls if m == "programmatic/session/admit"]
                    send_calls = [(m, p) for m, p in h.programmatic.calls if m == "programmatic/message/send"]
                    self.assertEqual(len(admit_calls), 1)
                    self.assertEqual(len(send_calls), 1)
                    admit_p = admit_calls[0][1]
                    send_p = send_calls[0][1]
                    self.assertEqual(admit_p.session_id, exp["session_id"])
                    self.assertEqual(send_p.session_id, exp["session_id"])
                    self.assertEqual(send_p.message_id, exp["message_id"])
                    self.assertEqual(send_p.model_id, exp["model_id"])
                    for snippet in exp["prompt_contains"]:
                        self.assertIn(snippet, send_p.text)
                    for marker in exp["retryable_true"]:
                        self.assertTrue(_is_retryable_model_failure(marker), msg=f"expected retryable: {marker!r}")
                    for marker in exp["retryable_false"]:
                        self.assertFalse(_is_retryable_model_failure(marker), msg=f"expected non-retryable: {marker!r}")
            return

        clock = FakeClock(setup.get("now_iso", "2026-12-15T14:00:00+08:00"))
        orig_state_now = wrist_state.now_cst
        orig_server_now = wrist_server.now_cst
        wrist_state.now_cst = clock.now_cst
        wrist_server.now_cst = clock.now_cst

        try:
            with tempfile.TemporaryDirectory(prefix="wrist_http_") as td:
                state_path = Path(td) / "wrist_pad_state.json"
                store = PadStateStore(state_path)

                if isinstance(setup.get("seed_proposal"), dict):
                    await store.set_active_proposal(**setup["seed_proposal"], now=clock.now_cst())
                if isinstance(setup.get("seed_slots"), list):
                    await store.set_quick_slots(setup["seed_slots"])

                dispatches: list[dict[str, Any]] = []
                feedbacks: list[dict[str, Any]] = []

                async def fake_dispatch(kind: str, target_id: str, title: str, action_goal: str) -> bool:
                    dispatches.append(
                        {"kind": kind, "target_id": target_id, "title": title, "action_goal": action_goal}
                    )
                    if setup.get("dispatch_raises"):
                        raise RuntimeError(f"injected:{setup['dispatch_raises']}")
                    return True

                async def fake_feedback(proposal_id: str, title: str, outcome: str, detail: str) -> bool:
                    feedbacks.append(
                        {"proposal_id": proposal_id, "title": title, "outcome": outcome, "detail": detail}
                    )
                    return True

                def _build_client(cur_store: PadStateStore) -> httpx.AsyncClient:
                    app = create_wrist_app(
                        cur_store,
                        lambda: TEST_BEARER_TOKEN,
                        dispatch_goal=fake_dispatch,
                        emit_feedback=fake_feedback,
                    )
                    return httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url="http://wrist.local",
                    )

                client = _build_client(store)
                try:
                    for step_idx, step in enumerate(case["steps"]):
                        ctx_msg = f"[{case['id']} step {step_idx}]"
                        if step.get("time_advance_sec"):
                            clock.advance(float(step["time_advance_sec"]))

                        if step.get("reload_store"):
                            await client.aclose()
                            store = PadStateStore(state_path)
                            client = _build_client(store)
                            continue

                        if "sweep_case" in step:
                            exp = step["expect"]
                            ttl = int(step.get("ttl_minutes", 5))
                            if step["sweep_case"] == "notified_true_once":
                                await store.set_active_proposal(
                                    proposal_id="prop_sw_notified",
                                    title="已震表提议",
                                    summary="超时应返回一次",
                                    action_goal="目标",
                                    ttl_minutes=ttl,
                                    notified=True,
                                    now=clock.now_cst(),
                                )
                                clock.advance(ttl * 60 - 10)
                                before = await store.sweep_expired_proposal()
                                self.assertIsNone(before, msg=ctx_msg)
                                clock.advance(15)
                                first = await store.sweep_expired_proposal()
                                self.assertIsNotNone(first, msg=ctx_msg)
                                self.assertEqual(first["proposal_id"], exp["first_sweep_id"], msg=ctx_msg)
                                second = await store.sweep_expired_proposal()
                                self.assertIsNone(second, msg=ctx_msg)
                            elif step["sweep_case"] == "notified_false_silent":
                                await store.set_active_proposal(
                                    proposal_id="prop_sw_silent",
                                    title="未震表提议",
                                    summary="超时静默清退",
                                    action_goal="目标",
                                    ttl_minutes=ttl,
                                    notified=False,
                                    now=clock.now_cst(),
                                )
                                clock.advance(ttl * 60 + 5)
                                after = await store.sweep_expired_proposal()
                                self.assertIsNone(after, msg=ctx_msg)
                                pad_after = await store.build_pad_projection()
                                self.assertIsNone(pad_after["proposal"], msg=ctx_msg)
                            continue

                        method = step["http"]
                        path = step["path"]
                        auth_mode = step.get("auth", "valid")
                        headers: dict[str, str] = {}
                        if auth_mode == "valid":
                            headers["Authorization"] = f"Bearer {TEST_BEARER_TOKEN}"
                        elif auth_mode == "lower_bearer":
                            headers["Authorization"] = f"bearer {TEST_BEARER_TOKEN}"
                        elif auth_mode.startswith("raw:"):
                            headers["Authorization"] = auth_mode[4:]

                        if "raw_body" in step:
                            headers["Content-Type"] = "application/json"
                            resp = await client.request(method, path, headers=headers, content=step["raw_body"].encode("utf-8"))
                        elif "body" in step:
                            resp = await client.request(method, path, headers=headers, json=step["body"])
                        else:
                            resp = await client.request(method, path, headers=headers)

                        exp = step["expect"]
                        self.assertEqual(resp.status_code, exp["status_code"], msg=f"{ctx_msg} status={resp.text}")
                        payload = resp.json()
                        if "json" in exp:
                            self.assertEqual(payload, exp["json"], msg=ctx_msg)
                        if "json_subset" in exp:
                            for k, v in exp["json_subset"].items():
                                self.assertEqual(payload.get(k), v, msg=f"{ctx_msg} key={k}")
                        if "dispatch_count" in exp:
                            self.assertEqual(len(dispatches), exp["dispatch_count"], msg=ctx_msg)
                        if "last_dispatch" in exp:
                            for k, v in exp["last_dispatch"].items():
                                self.assertEqual(dispatches[-1].get(k), v, msg=f"{ctx_msg} dispatch {k}")
                        if "feedback_count" in exp:
                            self.assertEqual(len(feedbacks), exp["feedback_count"], msg=ctx_msg)
                        if "last_feedback" in exp:
                            for k, v in exp["last_feedback"].items():
                                self.assertEqual(feedbacks[-1].get(k), v, msg=f"{ctx_msg} feedback {k}")
                finally:
                    await client.aclose()
        finally:
            wrist_state.now_cst = orig_state_now
            wrist_server.now_cst = orig_server_now

    _test.__doc__ = f"{case['id']}: {case['description']}"
    return _test


for _c in load_jsonl("04_decide_idempotency_and_feedback.jsonl"):
    setattr(Test04DecideIdempotencyAndFeedback, f"test_{_c['id']}", _make_decide_test(_c))


# ---------------------------------------------------------------------------
# Dataset 5: 严格 Pydantic Schema 校验负例
# ---------------------------------------------------------------------------


class Test05SchemaValidationNegatives(unittest.IsolatedAsyncioTestCase):
    pass


def _make_schema_negative_test(case: dict[str, Any]) -> Callable[[unittest.IsolatedAsyncioTestCase], Awaitable[None]]:
    async def _test(self: unittest.IsolatedAsyncioTestCase) -> None:
        async with WristPluginHarness({"now_iso": "2026-12-15T14:00:00+08:00", "ntfy_config": "disabled"}) as h:
            prep = await h.tools.prepare(case["tool"], case["args"])
            self.assertIsInstance(
                prep,
                str,
                msg=f"[{case['id']}] expected ValidationError string from prepare(), got {prep!r}",
            )
            for snippet in case["expect_error_contains"]:
                self.assertIn(snippet, prep, msg=f"[{case['id']}] missing expected substring {snippet!r} in {prep!r}")

    _test.__doc__ = f"{case['id']}: {case['description']}"
    return _test


for _c in load_jsonl("05_schema_validation_negatives.jsonl"):
    setattr(Test05SchemaValidationNegatives, f"test_{_c['id']}", _make_schema_negative_test(_c))


# ---------------------------------------------------------------------------
# Supplement 6: 真实 UDS 传输协议、RFC2047 编码、超时隔离与 0600 令牌文件
# ---------------------------------------------------------------------------


class Test06NtfyUdsAndSecurityBasics(unittest.IsolatedAsyncioTestCase):
    async def test_token_file_0600_idempotent_and_constant_time_verify(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wrist_tok_") as td:
            tok_path = Path(td) / "wrist_token"
            tok1 = ensure_token_file(tok_path)
            self.assertEqual(len(tok1), 64)
            self.assertEqual(stat.S_IMODE(os.stat(tok_path).st_mode), 0o600)
            tok2 = ensure_token_file(tok_path)
            self.assertEqual(tok1, tok2)
            self.assertTrue(verify_bearer_token(f"Bearer {tok1}", tok1))
            self.assertTrue(verify_bearer_token(f"bearer {tok1}", tok1))
            self.assertFalse(verify_bearer_token(f"Bearer {tok1}x", tok1))
            self.assertFalse(verify_bearer_token("Token " + tok1, tok1))
            self.assertFalse(verify_bearer_token(None, tok1))

    async def test_ntfy_uds_header_encoding_sanitization_and_failures(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wrist_uds_") as td:
            root = Path(td)
            sock_path = root / "ntfy.sock"
            cfg_path = root / "ntfy_config.json"

            srv = MockNtfyUdsServer(sock_path, mode="ok")
            await srv.start()
            try:
                cfg_path.write_text(
                    json.dumps(
                        {
                            "enabled": True,
                            "socket_path": str(sock_path),
                            "topic": "/chiu-uds-test",
                            "token": "tk_uds_synthetic",
                            "title_prefix": "啾啾",
                            "timeout_seconds": 0.5,
                        }
                    ),
                    encoding="utf-8",
                )
                client = NtfyUdsClient(cfg_path)

                # 1. ASCII-only credential stays raw ASCII in X-Title, reminder_id strips control/spaces
                st, detail = await client.send(
                    title="OTP 992011",
                    message="Use in 5 min",
                    priority="high",
                    reminder_id="rid \r\n injected_01",
                    use_prefix=False,
                )
                self.assertEqual((st, detail), ("sent", "http_200"))
                req0 = srv.requests[-1]
                self.assertEqual(req0.request_line, "POST /chiu-uds-test HTTP/1.1")
                self.assertEqual(req0.headers["authorization"], "Bearer tk_uds_synthetic")
                self.assertEqual(req0.headers["x-title"], "OTP 992011")
                self.assertEqual(req0.headers["x-priority"], "4")
                self.assertEqual(req0.headers["x-cache"], "yes")
                self.assertEqual(req0.headers["x-akashic-reminder-id"], "ridinjected_01")

                # 2. Chinese title uses RFC2047 UTF-8 Base64 encoding with prefix
                st2, _ = await client.send(
                    title="外卖到了",
                    message="南门柜子",
                    priority="default",
                    reminder_id="cn_01",
                    use_prefix=True,
                )
                self.assertEqual(st2, "sent")
                req1 = srv.requests[-1]
                self.assertTrue(req1.headers["x-title"].startswith("=?UTF-8?B?"))
                self.assertEqual(req1.headers["x-title"], _encode_header_utf8("啾啾 · 外卖到了"))
                self.assertEqual(req1.decoded_title, "啾啾 · 外卖到了")

                # 3. Empty response -> failed / empty_response
                srv.mode = "empty"
                st3, d3 = await client.send(title="空响应", message="test")
                self.assertEqual((st3, d3), ("failed", "empty_response"))

                # 4. Timeout -> failed / timeout
                srv.mode = "timeout"
                st4, d4 = await client.send(title="超时", message="test")
                self.assertEqual((st4, d4), ("failed", "timeout"))
            finally:
                await srv.close()

            # 5. Missing socket -> failed / socket_missing
            st5, d5 = await client.send(title="断连", message="test")
            self.assertEqual((st5, d5), ("failed", "socket_missing"))

    async def test_real_uds_listener_0600_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wrist_srv_") as td:
            root = Path(td)
            sock_path = root / "wrist.sock"
            store = PadStateStore(root / "wrist_pad_state.json")
            ctx = FakePluginContext(
                data_root=root,
                workspace=root,
                tools=FakeToolsRegistry(),
                watch_events=None,
                info_read=None,
                programmatic=None,
            )

            async def noop_dispatch(*_args: Any) -> bool:
                return True

            await start_wrist_listener(
                ctx,
                sock_path,
                store,
                lambda: TEST_BEARER_TOKEN,
                dispatch_goal=noop_dispatch,
            )
            try:
                self.assertTrue(sock_path.exists())
                self.assertEqual(stat.S_IMODE(os.stat(sock_path).st_mode), 0o600)
                transport = httpx.AsyncHTTPTransport(uds=str(sock_path))
                async with httpx.AsyncClient(transport=transport, base_url="http://wrist.uds") as client:
                    r_hz = await client.get("/healthz")
                    self.assertEqual(r_hz.status_code, 200)
                    self.assertEqual(r_hz.json()["schema_version"], 2)
                    r_pad = await client.get("/pad", headers={"Authorization": f"Bearer {TEST_BEARER_TOKEN}"})
                    self.assertEqual(r_pad.status_code, 200)
                    self.assertLess(len(r_pad.content), MAX_PROJECTION_BYTES)
            finally:
                await ctx.close()
            self.assertFalse(sock_path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
