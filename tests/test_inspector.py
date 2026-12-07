#!/usr/bin/env python3
"""End-to-end tests for inspector_core, local HTTP inspector_server, and hv.py CLI."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib import error, request

ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = ROOT / "benchmarks"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.inspector_core import inspect_with_annotations, list_benchmarks, load_benchmark  # noqa: E402
from tools.inspector_server import create_server  # noqa: E402


class TestInspectorCore(unittest.TestCase):
    def test_stealth_ai_annotations_and_fix_prompt(self) -> None:
        txt = (BENCH_DIR / "zh_stealth_ai_before.md").read_text(encoding="utf-8")
        res = inspect_with_annotations(
            txt,
            preset="essay",
            lock_terms="法律现实主义,GB/T 30354-2013,第四十一条",
        )
        self.assertGreaterEqual(res["report"]["ai_risk_score"], 46.0)
        high_sents = [s for s in res["sentences"] if s["severity"] == "high"]
        self.assertGreaterEqual(len(high_sents), 6)

        all_flagged_text = "\n".join(s["text"] for s in res["sentences"] if s["issues"])
        self.assertIn("凭常识就能看出底线失守了", all_flagged_text)
        self.assertIn("冷冰冰的解释", all_flagged_text)
        self.assertIn("先得实事求是地说", all_flagged_text)
        self.assertIn("对涉事企业处以高额罚款", all_flagged_text)

        prompt = res["fix_prompt"]
        self.assertIn("法律现实主义", prompt)
        self.assertIn("GB/T 30354-2013", prompt)
        self.assertIn("重点病灶句", prompt)
        self.assertIn("段首承上启下八股化", prompt)

    def test_benchmark_catalog_and_traversal_guard(self) -> None:
        items = list_benchmarks()
        ids = {x["id"] for x in items}
        self.assertIn("zh_stealth_ai", ids)
        loaded = load_benchmark("zh_stealth_ai")
        self.assertIn("罐车", loaded["before"])
        self.assertIn("法律现实主义", loaded["after"])
        with self.assertRaises(KeyError):
            load_benchmark("../README.md")


class TestInspectorHTTPServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.opener = request.build_opener(request.ProxyHandler({}))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def _get(self, path: str) -> tuple[int, str]:
        with self.opener.open(self.base_url + path, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")

    def _post(self, path: str, payload: dict) -> tuple[int, dict]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            self.base_url + path,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.opener.open(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_endpoints_end_to_end(self) -> None:
        st, html = self._get("/")
        self.assertEqual(st, 200)
        self.assertIn("Human-Voice Inspector", html)

        st, health_raw = self._get("/api/health")
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(health_raw)["ok"])

        st, bench_raw = self._get("/api/benchmarks/zh_stealth_ai")
        self.assertEqual(st, 200)
        bench = json.loads(bench_raw)

        st, insp = self._post(
            "/api/inspect",
            {"text": bench["before"], "preset": "essay", "lock_terms": bench["lock_terms"]},
        )
        self.assertEqual(st, 200)
        self.assertGreaterEqual(insp["report"]["ai_risk_score"], 46.0)
        self.assertTrue(insp["fix_prompt"])

        st, cmp_res = self._post(
            "/api/compare",
            {
                "before": bench["before"],
                "after": bench["after"],
                "preset": "essay",
                "lock_terms": bench["lock_terms"],
            },
        )
        self.assertEqual(st, 200)
        self.assertLessEqual(cmp_res["after_score"], 25.0)
        self.assertTrue(cmp_res["fact_lock"]["passed"])
        self.assertTrue(cmp_res["term_lock"]["passed"])

        st, voice_res = self._post(
            "/api/voice",
            {"samples": [bench["after"]], "name": "Law Essay Voice"},
        )
        self.assertEqual(st, 200)
        self.assertIn("# Voice Profile: Law Essay Voice", voice_res["markdown"])

    def test_invalid_benchmark_returns_404(self) -> None:
        with self.assertRaises(error.HTTPError) as ctx:
            self._get("/api/benchmarks/..%2FREADME.md")
        self.assertEqual(ctx.exception.code, 404)


class TestUnifiedCLI(unittest.TestCase):
    def test_hv_check_gate_and_report_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            report_path = Path(tmpdir) / "out.md"
            fail_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "hv.py"),
                    "check",
                    str(BENCH_DIR / "zh_stealth_ai_before.md"),
                    "--preset",
                    "essay",
                    "--fail-above",
                    "25",
                    "--report",
                    str(report_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(fail_proc.returncode, 1)
            self.assertTrue(report_path.is_file())
            self.assertIn("Human-Voice 文本检验报告", report_path.read_text(encoding="utf-8"))

            pass_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "hv.py"),
                    "check",
                    str(BENCH_DIR / "zh_stealth_ai_after.md"),
                    "--preset",
                    "essay",
                    "--fail-above",
                    "25",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(pass_proc.returncode, 0)
            data = json.loads(pass_proc.stdout)
            self.assertTrue(data["passed"])

    def test_hv_batch_directory_and_compare(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            d = Path(tmpdir)
            (d / "good.md").write_text(
                (BENCH_DIR / "human_control_zh.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (d / "good2.md").write_text(
                (BENCH_DIR / "human_control_en.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            batch_proc = subprocess.run(
                [sys.executable, str(ROOT / "hv.py"), "check", str(d), "--preset", "essay"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(batch_proc.returncode, 0)
            self.assertIn("Human-Voice Batch Check", batch_proc.stdout)

        cmp_proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "hv.py"),
                "compare",
                str(BENCH_DIR / "zh_academic_before.md"),
                str(BENCH_DIR / "zh_academic_after.md"),
                "--preset",
                "academic",
                "--lock-terms",
                "注意力机制,消融实验,F1分数,基线模型",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(cmp_proc.returncode, 0)
        self.assertIn("Term-Lock Guard   : PASS", cmp_proc.stdout)


if __name__ == "__main__":
    unittest.main()
