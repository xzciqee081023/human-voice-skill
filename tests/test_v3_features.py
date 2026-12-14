#!/usr/bin/env python3
"""Comprehensive tests for human-voice v3.0 features (Auto-Fix, SVG Cards, MCP, CI, Pages)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib import error, request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = ROOT / "benchmarks"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.auto_fixer import auto_fix_text, compute_line_diff, normalize_chat_endpoint  # noqa: E402
from tools.build_pages import PY_SOURCES, build_pages_bundle  # noqa: E402
from tools.card_svg import render_compare_card_svg, render_single_card_svg  # noqa: E402
from tools.ci_check import run_ci_check  # noqa: E402
from tools.inspector_core import compare_with_report, inspect_with_annotations  # noqa: E402
from tools.inspector_server import create_server  # noqa: E402


class TestAutoFixer(unittest.TestCase):
    def test_already_passing_skips_llm_calls(self) -> None:
        human_txt = (BENCH_DIR / "human_control_zh.md").read_text(encoding="utf-8")
        called = False

        def fail_if_called(_msgs: list[dict[str, str]]) -> str:
            nonlocal called
            called = True
            return ""

        res = auto_fix_text(human_txt, preset="essay", llm_callable=fail_if_called)
        self.assertTrue(res["passed"])
        self.assertTrue(res["already_passed"])
        self.assertEqual(res["rounds"], [])
        self.assertFalse(called)

    def test_multiloop_rejects_fact_loss_and_greasy_then_passes(self) -> None:
        before = (BENCH_DIR / "zh_academic_before.md").read_text(encoding="utf-8")
        terms = "注意力机制,消融实验,F1分数,基线模型"
        after_good = (
            "# 融合注意力机制的焊缝表面缺陷检测方法\n\n"
            "工业焊缝图像受金属反光和焊渣干扰，细小裂纹边界容易在卷积下采样时丢失。"
            "我们在主干网络嵌入轻量级注意力机制，重点增强裂纹边缘的局部响应。\n\n"
            "在包含 1,200 张焊缝图像的数据集上开展消融实验后，该结构的 F1分数相比未改进的基线模型更高，"
            "同时在多尺度特征融合下对背景噪声的抑制也更稳定。"
        )

        prompts_seen: list[str] = []
        round_counter = {"n": 0}

        def fake_llm(messages: list[dict[str, str]]) -> str:
            round_counter["n"] += 1
            prompts_seen.append(messages[-1]["content"])
            if round_counter["n"] == 1:
                # Round 1: greasy + drops locked term & facts
                return "家人们谁懂啊！！这个模型绝绝子🔥，效果直接拉满！"
            if round_counter["n"] == 2:
                # Round 2: clean prose wrapped in code fence, preserves terms & numbers
                return f"```markdown\n{after_good}\n```"
            return after_good

        res = auto_fix_text(
            before,
            preset="academic",
            lock_terms=terms,
            max_rounds=3,
            llm_callable=fake_llm,
        )
        self.assertTrue(res["passed"])
        self.assertFalse(res["already_passed"])
        self.assertEqual(len(res["rounds"]), 2)
        self.assertEqual(res["best_round"], 2)
        self.assertIn("Fact-Lock", prompts_seen[1])
        self.assertIn("Term-Lock", prompts_seen[1])
        self.assertLessEqual(res["final_score"], 25.0)
        self.assertTrue(res["comparison"]["fact_lock"]["passed"])
        self.assertTrue(res["comparison"]["term_lock"]["passed"])

    def test_best_of_n_keeps_better_round_when_later_round_regresses(self) -> None:
        before = (BENCH_DIR / "zh_tech_blog_before.md").read_text(encoding="utf-8")
        # Round 1: improves score without inventing numbers, though still > target 5.0
        r1_text = (
            "线上订单查询接口在高峰期延迟上升，排查发现历史遗留代码里的模糊匹配破坏了索引结构，"
            "触发全表扫描。值得一提的是，我们在重构索引字段后引入了 Redis 缓存，"
            "同时也补全了慢日志告警机制。综上所述，平衡开发效率与运行成本仍需持续打磨。"
        )
        r2_text = "家人们谁懂啊，服务器崩了，太难了！！"

        calls = {"n": 0}

        def fake_llm(_msgs: list[dict[str, str]]) -> str:
            calls["n"] += 1
            return r1_text if calls["n"] == 1 else r2_text

        res = auto_fix_text(before, preset="tech", target_score=5.0, max_rounds=2, llm_callable=fake_llm)
        self.assertFalse(res["passed"])
        self.assertEqual(res["best_round"], 1)
        self.assertEqual(res["final_text"], r1_text)

    def test_rejected_short_candidate_cannot_certify_failing_original(self) -> None:
        before = (BENCH_DIR / "zh_tech_blog_before.md").read_text(encoding="utf-8")
        res = auto_fix_text(before, preset="tech", max_rounds=1, llm_callable=lambda _: "我去看了日志。")
        self.assertFalse(res["rounds"][0]["accepted_as_best"])
        self.assertEqual(res["final_text"], before)
        self.assertGreater(res["final_score"], res["target_score"])
        self.assertFalse(res["passed"])

    def test_mock_openai_http_endpoint_and_key_redaction(self) -> None:
        secret_key = "sk-super-secret-test-999"
        before_in = (BENCH_DIR / "zh_workplace_before.md").read_text(encoding="utf-8")
        human_out = (
            "# Q3 结算模块延期说明与下周安排\n\n"
            "本期 Q3 结算模块没能按原计划上线。直接原因是周中临时插入了新的口径变更，"
            "加上第三方联调排期没留够缓冲，前面返工吃掉了整段联调窗口。\n\n"
            "接下来只盯三件具体事：研发和产品把需求变更冻结线拉出来，中途不再加塞；"
            "测试补齐核心结算链路的自动化用例，跑通再封板；排期表按实际依赖工期重排，确认责任人后再发版。"
        )

        class MockLLMHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                if self.path == "/fail/chat/completions":
                    body = json.dumps({"error": f"bad key {secret_key}"}).encode("utf-8")
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                payload = {"choices": [{"message": {"content": human_out}}]}
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockLLMHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{srv.server_address[1]}/v1"
            res = auto_fix_text(
                before_in,
                preset="workplace",
                api_base=base,
                api_key=secret_key,
                model="mock-model",
            )
            self.assertTrue(res["passed"])
            self.assertEqual(len(res["rounds"]), 1)

            with self.assertRaises(RuntimeError) as ctx:
                auto_fix_text(
                    before_in,
                    preset="workplace",
                    api_base=f"http://127.0.0.1:{srv.server_address[1]}/fail",
                    api_key=secret_key,
                )
            self.assertNotIn(secret_key, str(ctx.exception))
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=3)

        with self.assertRaises(ValueError):
            normalize_chat_endpoint("file:///etc/passwd")

        diff = compute_line_diff("a\nb\n", "a\nc\n")
        self.assertEqual([d["type"] for d in diff], ["equal", "delete", "insert"])


class TestCardSVG(unittest.TestCase):
    def test_single_and_compare_svg_valid_xml_and_escaped(self) -> None:
        before = (BENCH_DIR / "zh_stealth_ai_before.md").read_text(encoding="utf-8")
        after = (BENCH_DIR / "zh_stealth_ai_after.md").read_text(encoding="utf-8")
        terms = "法律现实主义,法条主义,GB/T 30354-2013,GB 44917-2024,第四十一条,第一百三十二条"

        insp = inspect_with_annotations(before, preset="essay", lock_terms=terms)
        single_svg = render_single_card_svg(insp["report"], title="XSS <script>alert(1)</script>")
        self.assertNotIn("<script>", single_svg)
        self.assertIn("&lt;script&gt;", single_svg)
        root1 = ET.fromstring(single_svg)
        self.assertTrue(root1.tag.endswith("svg"))

        cmp_res = compare_with_report(before, after, preset="essay", lock_terms=terms)
        cmp_svg = render_compare_card_svg(cmp_res, title="Stealth AI Rewrite")
        root2 = ET.fromstring(cmp_svg)
        self.assertTrue(root2.tag.endswith("svg"))
        self.assertGreaterEqual(cmp_res["before_score"], 46.0)
        self.assertLessEqual(cmp_res["after_score"], 25.0)
        self.assertIn(f"{cmp_res['before_score']:.1f}", cmp_svg)
        self.assertIn(f"{cmp_res['after_score']:.1f}", cmp_svg)
        self.assertIn("Emotional Flatness", cmp_svg)
        self.assertIn("PASS (6)", cmp_svg)


class TestMCPServer(unittest.TestCase):
    def test_stdio_mcp_roundtrip(self) -> None:
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "hv.py"), "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        assert proc.stdin and proc.stdout

        def rpc(obj: dict) -> dict | None:
            raw = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
            proc.stdin.write(raw)
            proc.stdin.flush()
            if "id" not in obj:
                return None
            line = proc.stdout.readline()
            self.assertTrue(line, "Expected JSON-RPC response line")
            return json.loads(line.decode("utf-8"))

        try:
            init_res = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
            self.assertEqual(init_res["result"]["serverInfo"]["name"], "human-voice")

            # Notification should not emit output
            rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})

            list_res = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = {t["name"] for t in list_res["result"]["tools"]}
            self.assertEqual(
                tool_names,
                {"audit_text", "compare_rewrite", "extract_voice_dna", "render_audit_card_svg"},
            )

            before_txt = (BENCH_DIR / "zh_workplace_before.md").read_text(encoding="utf-8")
            after_txt = (BENCH_DIR / "zh_workplace_after.md").read_text(encoding="utf-8")

            audit_res = rpc({
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "audit_text", "arguments": {"text": before_txt, "preset": "workplace"}},
            })
            self.assertFalse(audit_res["result"]["isError"])
            audit_payload = json.loads(audit_res["result"]["content"][0]["text"])
            self.assertGreater(audit_payload["report"]["ai_risk_score"], 25.0)

            card_res = rpc({
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "render_audit_card_svg",
                    "arguments": {"text": before_txt, "after": after_txt, "preset": "workplace"},
                },
            })
            self.assertFalse(card_res["result"]["isError"])
            self.assertIn("<svg", card_res["result"]["content"][0]["text"])

            bad_res = rpc({
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "audit_text", "arguments": {"text": ""}},
            })
            self.assertTrue(bad_res["result"]["isError"])
        finally:
            proc.stdin.close()
            proc.wait(timeout=5)
            proc.stdout.close()
            proc.stderr.close()


class TestCIAndPagesBuilder(unittest.TestCase):
    def test_ci_check_gate_and_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pass_file = tdir / "good.md"
            pass_file.write_text((BENCH_DIR / "human_control_zh.md").read_text(encoding="utf-8"), encoding="utf-8")
            badge_json = tdir / "badge.json"
            comment_md = tdir / "comment.md"
            summary_md = tdir / "summary.md"
            gh_out = tdir / "gh_out.txt"

            old_sum = os.environ.get("GITHUB_STEP_SUMMARY")
            old_out = os.environ.get("GITHUB_OUTPUT")
            os.environ["GITHUB_STEP_SUMMARY"] = str(summary_md)
            os.environ["GITHUB_OUTPUT"] = str(gh_out)
            try:
                code_pass, _ = run_ci_check(
                    paths=str(pass_file),
                    preset="essay",
                    badge_json_path=str(badge_json),
                    comment_out_path=str(comment_md),
                )
            finally:
                if old_sum is None:
                    os.environ.pop("GITHUB_STEP_SUMMARY", None)
                else:
                    os.environ["GITHUB_STEP_SUMMARY"] = old_sum
                if old_out is None:
                    os.environ.pop("GITHUB_OUTPUT", None)
                else:
                    os.environ["GITHUB_OUTPUT"] = old_out

            self.assertEqual(code_pass, 0)
            badge = json.loads(badge_json.read_text(encoding="utf-8"))
            self.assertEqual(badge["color"], "brightgreen")
            self.assertIn("<!-- human-voice-gate -->", comment_md.read_text(encoding="utf-8"))
            self.assertIn("passed=true", gh_out.read_text(encoding="utf-8"))
            self.assertIn("Human-Voice Quality Gate", summary_md.read_text(encoding="utf-8"))

            fail_code, _ = run_ci_check(paths=str(BENCH_DIR / "zh_stealth_ai_before.md"), preset="essay")
            self.assertEqual(fail_code, 1)

    def test_build_pages_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "_site"
            info = build_pages_bundle(out)
            self.assertGreater(info["file_count"], 10)
            idx_html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("window.__HV_STATIC_MODE__ = true;", idx_html)
            self.assertTrue((out / ".nojekyll").is_file())
            manifest = json.loads((out / "py" / "manifest.json").read_text(encoding="utf-8"))
            for rel in PY_SOURCES:
                self.assertIn(rel, manifest["files"])
                self.assertTrue((out / "py" / rel).is_file())


class TestV3HTTPServerEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_server("127.0.0.1", 0)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.opener = request.build_opener(request.ProxyHandler({}))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def _post(self, path: str, payload: dict) -> tuple[int, dict]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            self.base_url + path,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_health_card_and_autofix_validation(self) -> None:
        with self.opener.open(self.base_url + "/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(health["version"], "3.3.0")

        before = (BENCH_DIR / "zh_workplace_before.md").read_text(encoding="utf-8")
        after = (BENCH_DIR / "zh_workplace_after.md").read_text(encoding="utf-8")
        st, card_res = self._post("/api/card", {"before": before, "after": after, "preset": "workplace"})
        self.assertEqual(st, 200)
        self.assertIn("<svg", card_res["svg"])

        st_bad, bad_res = self._post("/api/autofix", {"text": before, "api_base": "ftp://bad.local"})
        self.assertEqual(st_bad, 400)
        self.assertIn("http://", bad_res["error"])

        human = (BENCH_DIR / "human_control_en.md").read_text(encoding="utf-8")
        st_ok, ok_res = self._post("/api/autofix", {"text": human, "preset": "essay"})
        self.assertEqual(st_ok, 200)
        self.assertTrue(ok_res["already_passed"])


if __name__ == "__main__":
    unittest.main()
