#!/usr/bin/env python3
"""隔离的 wrist@local v0.7.0 端云联调回放服务（供 Vela 5.0 模拟器真机级回放 JSONL 测试集）。

仅绑定测试端口，使用合成令牌，零触碰生产 ~/.akashic/workspace/plugin-data/。
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

SUITE_DIR = Path(__file__).resolve().parent
DATASETS_DIR = SUITE_DIR / "datasets"


def _resolve_import_paths() -> None:
    wrist_parent = os.environ.get("WRIST_PLUGIN_PARENT") or "/home/namei/.akashic/workspace/plugin-src"
    if wrist_parent not in sys.path:
        sys.path.insert(0, wrist_parent)
    rs_base = Path("/var/lib/akashic-native-release/runtime-sources")
    if rs_base.is_dir():
        cands = sorted(
            (p for p in rs_base.iterdir() if (p / "agent").is_dir() and (p / "plugins").is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if cands and str(cands[0]) not in sys.path:
            sys.path.insert(0, str(cands[0]))


_resolve_import_paths()

from fastapi import Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
import uvicorn  # noqa: E402

from wrist.server import create_wrist_app  # noqa: E402
from wrist.state import PadStateStore, now_cst  # noqa: E402

E2E_TOKEN = "e2e-watch-demo-token-2026-synthetic"


def load_case(filename: str, case_id: str) -> dict[str, Any]:
    for line in (DATASETS_DIR / filename).read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        obj = json.loads(raw)
        if obj.get("id") == case_id:
            return obj
    raise KeyError(f"Case {case_id} not found in {filename}")


def build_e2e_app(state_dir: Path):
    store = PadStateStore(state_dir / "e2e_pad_state.json")
    events_log: dict[str, list[dict[str, Any]]] = {
        "pad_fetches": [],
        "dispatches": [],
        "feedbacks": [],
    }

    async def spy_dispatch(kind: str, target_id: str, title: str, action_goal: str) -> bool:
        events_log["dispatches"].append(
            {
                "kind": kind,
                "target_id": target_id,
                "title": title,
                "action_goal": action_goal,
            }
        )
        print(f"[e2e-server] DISPATCH kind={kind} target_id={target_id} title={title!r}", flush=True)
        return True

    async def spy_feedback(proposal_id: str, title: str, outcome: str, detail: str) -> bool:
        events_log["feedbacks"].append(
            {
                "proposal_id": proposal_id,
                "title": title,
                "outcome": outcome,
                "detail": detail,
            }
        )
        print(f"[e2e-server] FEEDBACK id={proposal_id} outcome={outcome} title={title!r}", flush=True)
        return True

    app = create_wrist_app(
        store,
        lambda: E2E_TOKEN,
        dispatch_goal=spy_dispatch,
        emit_feedback=spy_feedback,
    )

    @app.middleware("http")
    async def log_watch_requests(request: Request, call_next):
        resp = await call_next(request)
        if request.url.path in ("/pad", "/decide"):
            print(f"[e2e-server] {request.method} {request.url.path} -> {resp.status_code}", flush=True)
            if request.url.path == "/pad" and resp.status_code == 200:
                events_log["pad_fetches"].append({"ts": now_cst().isoformat(timespec="seconds")})
        return resp

    async def _reset_store() -> None:
        async with store._lock:
            store._state["companion_line"] = "在陪着你呀"
            store._state["expression"] = None
            store._state["active_proposal"] = None
            store._state["quick_slots"] = []
            store._state["slot_cooldowns"] = {}
            store._persist_sync()

    @app.post("/__e2e/scene/{scene_name}")
    async def set_scene(scene_name: str) -> JSONResponse:
        await _reset_store()
        cur = now_cst()

        if scene_name == "pt_03_express_happy":
            case = load_case("03_pad_and_tools.jsonl", "pt_03_wrist_express_silent_default")
            args = case["steps"][0]["args"]
            await store.set_expression(
                text=args["text"],
                mood=args["mood"],
                ttl_minutes=args["ttl_minutes"],
                now=cur,
            )
        elif scene_name == "pt_07_express_sleepy":
            case = load_case("03_pad_and_tools.jsonl", "pt_07_wrist_express_mood_only_no_text")
            args = case["steps"][0]["args"]
            await store.set_expression(
                text=args["text"],
                mood=args["mood"],
                ttl_minutes=args["ttl_minutes"],
                now=cur,
            )
        elif scene_name == "pt_10_slots_dual":
            case = load_case("03_pad_and_tools.jsonl", "pt_10_wrist_slots_set_two_and_no_goal_leak")
            args = case["steps"][0]["args"]
            await store.set_quick_slots(args["slots"])
            await store.set_expression(text="午后喝杯咖啡提提神吗", mood="care", ttl_minutes=60, now=cur)
        elif scene_name == "pt_13_proposal":
            case = load_case("03_pad_and_tools.jsonl", "pt_13_wrist_propose_sent_persists_and_strips_goal")
            args = case["steps"][0]["args"]
            await store.set_active_proposal(
                proposal_id=args["proposal_id"],
                title=args["title"],
                summary=args["summary"],
                action_goal=args["action_goal"],
                mood=args["mood"],
                approve_label=args["approve_label"],
                reject_label=args["reject_label"],
                ttl_minutes=args["ttl_minutes"],
                notified=True,
                now=cur,
            )
        elif scene_name == "pt_16_stress_1kb":
            case = load_case("03_pad_and_tools.jsonl", "pt_16_pad_projection_under_1024_bytes_stress")
            s0 = case["steps"][0]["args"]
            s1 = case["steps"][1]["args"]
            s2 = case["steps"][2]["args"]
            await store.set_expression(text=s0["text"], mood=s0["mood"], ttl_minutes=s0["ttl_minutes"], now=cur)
            await store.set_quick_slots(s1["slots"])
            await store.set_active_proposal(
                proposal_id=s2["proposal_id"],
                title=s2["title"],
                summary=s2["summary"],
                action_goal=s2["action_goal"],
                mood=s2["mood"],
                approve_label=s2["approve_label"],
                reject_label=s2["reject_label"],
                ttl_minutes=s2["ttl_minutes"],
                notified=True,
                now=cur,
            )
        else:
            return JSONResponse(status_code=404, content={"ok": False, "error": f"unknown scene: {scene_name}"})

        proj = await store.build_pad_projection(now=cur)
        compact_len = len(json.dumps(proj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        return JSONResponse(
            status_code=200,
            content={"ok": True, "scene": scene_name, "pad_utf8_bytes": compact_len, "projection": proj},
        )

    @app.get("/__e2e/events")
    async def get_events() -> JSONResponse:
        return JSONResponse(status_code=200, content=events_log)

    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=18237)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="wrist_e2e_srv_") as td:
        app = build_e2e_app(Path(td))
        print(f"[e2e-server] Listening on http://{args.host}:{args.port}", flush=True)
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
