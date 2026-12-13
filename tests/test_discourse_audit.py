#!/usr/bin/env python3
"""Unit tests for Stage 1 discourse-level audit (tools/discourse_audit.py)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_pages import PY_SOURCES, PYODIDE_CORE_FILES, build_pages_bundle  # noqa: E402
from tools.discourse_audit import (  # noqa: E402
    analyze_discourse,
    format_discourse_cli_summary,
    render_discourse_markdown,
)
from tools.inspector_core import inspect_with_annotations  # noqa: E402
from tools.inspector_server import create_server  # noqa: E402


WEAK_DISCOURSE_SAMPLE = """\
随着人工智能技术的不断发展，在当今数字化时代，企业正面临前所未有的转型机遇与挑战。我们需要以系统思维看待这一历史性浪潮，把握时代赋予的红利。

首先，组织需要建立更加开放的心态，积极拥抱变革与创新，不断提升核心竞争力，让团队在复杂环境中保持敏锐洞察力。

其次，技术架构也应当注重前瞻性布局，持续优化协同效率，全面提升整体运营水平，确保业务在长远发展中行稳致远。

此外，人才培养同样至关重要，必须激发员工主观能动性，打造富有凝聚力的企业文化，推动各项工作迈上新台阶。

最后，综上所述，展望未来，让我们一起携手共进，相信在不久的将来必将谱写新篇章，未来可期。
"""

STRONG_DISCOURSE_SAMPLE = """\
上周四凌晨两点，我们的结算队列突然积压了 14 万条消息，核心原因是上游把重试间隔从 500ms 改成了 50ms。

排查前 20 分钟我们一直在看数据库慢查询，但监控显示 MySQL CPU 只有 18%，真正的瓶颈其实卡在 Redis 分布式锁的争抢上。

把重试间隔回调到 500ms 并加上 20% 随机抖动后，队列在 6 分钟内恢复平稳；代价是峰值延迟增加了 120ms，但换来了系统不雪崩。

回到开头那 14 万条积压消息，这次事故留下的底线很简单：任何重试策略上线前，必须先压测锁竞争上限，再谈吞吐优化。
"""


class TestDiscourseAudit(unittest.TestCase):
    def test_zero_third_party_dependencies(self) -> None:
        src = (ROOT / "tools" / "discourse_audit.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        allowed_local = {"text_utils"}
        stdlib = set(sys.stdlib_module_names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, stdlib | allowed_local, f"Non-stdlib import: {top}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertIn(top, stdlib | allowed_local, f"Non-stdlib import: {top}")

    def test_detects_weak_discourse_all_four_dimensions_with_anchors(self) -> None:
        res = analyze_discourse(WEAK_DISCOURSE_SAMPLE, preset="essay")
        self.assertEqual(res["score_direction"], "higher_is_better")
        self.assertEqual(res["paragraph_count"], 5)
        self.assertLess(res["overall_score"], 65.0)
        dims = res["dimensions"]
        self.assertEqual(
            set(dims.keys()),
            {"opening_clarity", "transition_flow", "density_rhythm", "ending_echo"},
        )
        hit_dims = {f["dimension"] for f in res["findings"]}
        self.assertIn("opening_clarity", hit_dims)
        self.assertIn("transition_flow", hit_dims)
        self.assertIn("density_rhythm", hit_dims)
        self.assertIn("ending_echo", hit_dims)

        for f in res["findings"]:
            self.assertGreaterEqual(f["paragraph_index"], 1)
            self.assertGreaterEqual(f["line_start"], 1)
            self.assertGreaterEqual(f["line_end"], f["line_start"])
            self.assertTrue(f["rationale"])
            self.assertTrue(f["suggestion"])
            self.assertTrue(f["evidence"])

    def test_recognizes_strong_discourse_and_emits_keep_strengths(self) -> None:
        res = analyze_discourse(STRONG_DISCOURSE_SAMPLE, preset="tech")
        self.assertGreaterEqual(res["overall_score"], 80.0)
        self.assertEqual(res["verdict"], "STRONG_STRUCTURE")
        self.assertGreaterEqual(len(res["strengths"]), 2)
        for s in res["strengths"]:
            self.assertGreaterEqual(s["paragraph_index"], 1)
            self.assertGreaterEqual(s["line_start"], 1)
            self.assertTrue(s["highlight"])
            self.assertTrue(s["keep_advice"])

        md = render_discourse_markdown(res)
        self.assertIn("篇章结构诊断", md)
        self.assertIn("篇章优点与保留建议", md)
        summary = format_discourse_cli_summary(res)
        self.assertIn("Discourse Structure Audit", summary)

    def test_inspector_core_and_build_pages_integration(self) -> None:
        insp = inspect_with_annotations(WEAK_DISCOURSE_SAMPLE, preset="essay")
        self.assertIn("discourse", insp)
        self.assertIn("篇章结构诊断", insp["report_markdown"])
        self.assertIn("篇章结构优化重点", insp["fix_prompt"])

        self.assertEqual(len(PY_SOURCES), 8)
        self.assertIn("tools/discourse_audit.py", PY_SOURCES)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "_site"
            build_pages_bundle(out)
            manifest = json.loads((out / "py" / "manifest.json").read_text(encoding="utf-8"))
            self.assertIn("tools/discourse_audit.py", manifest["files"])
            self.assertTrue((out / "py" / "tools" / "discourse_audit.py").is_file())
            self.assertFalse((out / "py" / "tools" / "ppt_audit").exists())

    def test_hv_cli_check_json_includes_discourse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "sample.md"
            sample.write_text(STRONG_DISCOURSE_SAMPLE, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "hv.py"), "check", str(sample), "--preset", "tech", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertIn(proc.returncode, (0, 1))
            data = json.loads(proc.stdout)
            self.assertIn("discourse", data)
            self.assertIn("dimensions", data["discourse"])

    def test_simple_fix_prompt_is_jargon_free_and_preserves_constraints(self) -> None:
        insp = inspect_with_annotations(
            WEAK_DISCOURSE_SAMPLE,
            preset="tech",
            lock_terms="数字化时代,核心竞争力",
        )
        simple = insp.get("simple_fix_prompt", "")
        self.assertTrue(simple)
        self.assertNotIn("Fact-Lock", simple)
        self.assertNotIn("Term-Lock", simple)
        self.assertNotIn("Gen-2", simple)
        self.assertIn("数字化时代、核心竞争力", simple)
        self.assertIn("随着人工智能技术的不断发展", simple)

    def test_server_health_endpoint_supports_lan_and_localhost(self) -> None:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for host, expect_lan in (("127.0.0.1", False), ("0.0.0.0", True)):
            srv = create_server(host, 0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(data["ok"])
                    if expect_lan and srv.lan_url:
                        self.assertEqual(data["lan_url"], srv.lan_url)
                    elif not expect_lan:
                        self.assertIsNone(data["lan_url"])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_build_pages_bundle_self_hosted_pyodide_and_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fake_cache = tmp_path / "cache"
            fake_cache.mkdir()
            for fname in PYODIDE_CORE_FILES:
                (fake_cache / fname).write_text(f"dummy-{fname}", encoding="utf-8")

            out_dir = tmp_path / "_site_china"
            zip_out = tmp_path / "_site_china.zip"
            info = build_pages_bundle(
                out_dir,
                bundle_pyodide=True,
                pyodide_cache_dir=fake_cache,
                make_zip=zip_out,
            )
            self.assertTrue(info["pyodide_local"])
            self.assertFalse(any("ppt_audit" in f for f in info["files"]))
            for fname in PYODIDE_CORE_FILES:
                self.assertTrue((out_dir / "pyodide" / fname).is_file())

            manifest = json.loads((out_dir / "py" / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["pyodide_local"])
            self.assertTrue(zip_out.is_file())
            with zipfile.ZipFile(zip_out, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("index.html", names)
                self.assertIn("py/manifest.json", names)
                self.assertIn("pyodide/pyodide.asm.wasm", names)


if __name__ == "__main__":
    unittest.main()
