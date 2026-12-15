#!/usr/bin/env python3
"""Akashic Wrist v0.7.0 测试集一键运行器。

自动探测包含 fastapi/httpx/pydantic 的 Python 环境（优先当前解释器，其次 Akashic bridge venv），
按数据集汇总执行结果，并可选导出结构化 JSON 测试报告。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest


SUITE_DIR = Path(__file__).resolve().parent


def _has_required_deps() -> bool:
    return all(importlib.util.find_spec(mod) is not None for mod in ("fastapi", "httpx", "pydantic", "uvicorn"))


def _find_bridge_python() -> str | None:
    base = Path("/var/lib/akashic-native-release/bridge-venvs")
    if not base.is_dir():
        return None
    cands = sorted(
        (p / "bin" / "python" for p in base.iterdir() if (p / "bin" / "python").is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for py in cands:
        return str(py)
    return None


def _ensure_interpreter_reexec() -> None:
    if _has_required_deps() or os.environ.get("WRIST_TEST_REEXEC") == "1":
        return
    bridge_py = _find_bridge_python()
    if not bridge_py:
        print(
            "ERROR: Missing dependencies (fastapi/httpx/pydantic/uvicorn) and no Akashic bridge venv found.",
            file=sys.stderr,
        )
        sys.exit(2)
    env = dict(os.environ)
    env["WRIST_TEST_REEXEC"] = "1"
    proc = subprocess.run([bridge_py, str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
    sys.exit(proc.returncode)


class StructuredTestResult(unittest.TestResult):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[dict[str, object]] = []
        self._starts: dict[str, float] = {}

    def startTest(self, test: unittest.TestCase) -> None:
        super().startTest(test)
        self._starts[test.id()] = time.perf_counter()

    def _finish(self, test: unittest.TestCase, status: str, detail: str = "") -> None:
        elapsed_ms = round((time.perf_counter() - self._starts.get(test.id(), time.perf_counter())) * 1000.0, 2)
        self.records.append(
            {
                "id": test.id(),
                "suite": test.__class__.__name__,
                "name": test._testMethodName,
                "status": status,
                "elapsed_ms": elapsed_ms,
                "detail": detail,
            }
        )

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self._finish(test, "passed")

    def addFailure(self, test: unittest.TestCase, err: object) -> None:
        super().addFailure(test, err)  # type: ignore[arg-type]
        self._finish(test, "failed", self.failures[-1][1])

    def addError(self, test: unittest.TestCase, err: object) -> None:
        super().addError(test, err)  # type: ignore[arg-type]
        self._finish(test, "error", self.errors[-1][1])

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        super().addSkip(test, reason)
        self._finish(test, "skipped", reason)


def main() -> int:
    _ensure_interpreter_reexec()

    parser = argparse.ArgumentParser(description="Run Akashic Wrist v0.7.0 structured test suite")
    parser.add_argument(
        "--dataset",
        default="",
        help="Optional substring filter on suite/dataset/test name (e.g. '02_notification_gates', '02', 'cd_02')",
    )
    parser.add_argument("--json-report", default="", help="Optional path to write JSON execution report")
    parser.add_argument("-v", "--verbose", action="store_true", help="Print every individual test case")
    parser.add_argument("--show-logs", action="store_true", help="Show internal wrist plugin warning/error logs")
    args = parser.parse_args()

    if not args.show_logs:
        logging.getLogger("wrist").setLevel(logging.CRITICAL)

    if str(SUITE_DIR) not in sys.path:
        sys.path.insert(0, str(SUITE_DIR))
    import test_wrist_v070_suite as suite_mod  # noqa: E402

    loader = unittest.TestLoader()
    full_suite = loader.loadTestsFromModule(suite_mod)

    selected = unittest.TestSuite()
    raw_needle = args.dataset.strip().lower()
    norm_needle = raw_needle.replace("_", "").replace("-", "").replace(".jsonl", "")
    for group in full_suite:
        for test in group:
            tid = test.id().lower()
            norm_tid = tid.replace("_", "").replace("-", "")
            if not raw_needle or raw_needle in tid or norm_needle in norm_tid:
                selected.addTest(test)

    if selected.countTestCases() == 0:
        print(f"ERROR: No test cases matched --dataset {args.dataset!r}", file=sys.stderr)
        return 2

    t0 = time.perf_counter()
    result = StructuredTestResult()
    selected.run(result)
    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    by_suite: dict[str, dict[str, int]] = {}
    for rec in result.records:
        sname = str(rec["suite"])
        bucket = by_suite.setdefault(sname, {"total": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0})
        bucket["total"] += 1
        st = str(rec["status"])
        bucket[st] = bucket.get(st, 0) + 1
        if args.verbose or st in ("failed", "error"):
            mark = "PASS" if st == "passed" else st.upper()
            print(f"[{mark}] {rec['suite']}.{rec['name']} ({rec['elapsed_ms']} ms)")
            if rec["detail"]:
                print(rec["detail"])

    print("\n=== Akashic Wrist v0.7.0 Test Suite Summary ===")
    print(f"{'Suite':<38} {'Total':>6} {'Pass':>6} {'Fail':>6} {'Err':>6}")
    print("-" * 66)
    for sname, stats in by_suite.items():
        print(f"{sname:<38} {stats['total']:>6} {stats['passed']:>6} {stats['failed']:>6} {stats['error']:>6}")
    print("-" * 66)
    passed_n = sum(1 for r in result.records if r["status"] == "passed")
    failed_n = len(result.failures)
    err_n = len(result.errors)
    print(
        f"{'TOTAL':<38} {len(result.records):>6} {passed_n:>6} {failed_n:>6} {err_n:>6}  ({total_ms} ms)"
    )

    if args.json_report:
        report = {
            "total": len(result.records),
            "passed": passed_n,
            "failed": failed_n,
            "errors": err_n,
            "elapsed_ms": total_ms,
            "suites": by_suite,
            "cases": result.records,
        }
        out_path = Path(args.json_report)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"JSON report written to: {out_path}")

    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
