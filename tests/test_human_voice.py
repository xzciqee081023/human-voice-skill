#!/usr/bin/env python3
"""Unit tests for human-voice v2: audit.py, voice_extract.py, text_utils.py, Fact/Term-Lock, and human controls."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "skills" / "human-voice" / "scripts"
BENCH_DIR = ROOT / "benchmarks"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from audit import analyze_text, compare_reports  # noqa: E402
from text_utils import extract_fact_tokens, split_sentences  # noqa: E402
from voice_extract import extract_voice_profile, render_profile_markdown  # noqa: E402


class TestTextUtils(unittest.TestCase):
    def test_split_sentences_protects_versions_decimals_and_abbreviations(self) -> None:
        sample = "We upgraded to v2.1.3 (e.g. Redis 7.2) in 3.5 seconds. Next, check Dr. Wang's note!"
        sents = split_sentences(sample)
        self.assertEqual(len(sents), 2)
        self.assertIn("v2.1.3", sents[0])
        self.assertIn("3.5 seconds", sents[0])
        self.assertIn("Dr. Wang's note!", sents[1])

    def test_code_block_protection(self) -> None:
        md = (
            "昨天把登录超时的 bug 修好了。\n\n"
            "```python\n"
            "# 值得注意的是 综上所述 In conclusion delve tapestry\n"
            "msg = '不仅如此，而且还要赋能抓手闭环'\n"
            "```\n\n"
            "线上跑了一晚，P99 稳在 14 ms。"
        )
        rep = analyze_text(md, preset="tech")
        self.assertEqual(rep["dimensions"]["lexical_cliche"], 0.0)
        self.assertLessEqual(rep["ai_risk_score"], 25.0)

    def test_extract_fact_tokens_strips_list_indices_and_keeps_inline_code(self) -> None:
        txt = "1. 升级到 v2.4.1 后，`X-Request-ID` 把耗时从 1,500 ms 降到 18 ms。\n2. 下周继续观察。"
        facts = extract_fact_tokens(txt)
        self.assertIn("v2.4.1", facts["versions"])
        self.assertIn("X-Request-ID", facts["inline_code"])
        self.assertIn("1500", facts["numbers"])
        self.assertIn("18", facts["numbers"])
        self.assertNotIn("1", facts["numbers"])
        self.assertNotIn("2", facts["numbers"])


class TestBenchmarksAndControls(unittest.TestCase):
    CASES = [
        ("zh_tech_blog_before.md", "zh_tech_blog_after.md", "tech", "zh", None),
        ("zh_essay_before.md", "zh_essay_after.md", "essay", "zh", None),
        ("zh_workplace_before.md", "zh_workplace_after.md", "workplace", "zh", None),
        ("en_tech_before.md", "en_tech_after.md", "tech", "en", None),
        ("zh_academic_before.md", "zh_academic_after.md", "academic", "zh", ["注意力机制", "消融实验", "F1分数", "基线模型"]),
        ("zh_social_before.md", "zh_social_after.md", "social", "zh", None),
        (
            "zh_stealth_ai_before.md",
            "zh_stealth_ai_after.md",
            "essay",
            "zh",
            ["法律现实主义", "法条主义", "GB/T 30354-2013", "GB 44917-2024", "第四十一条", "第一百三十二条"],
        ),
    ]

    def test_all_six_benchmarks_fail_before_and_pass_after(self) -> None:
        for before_name, after_name, preset, expected_lang, lock_terms in self.CASES:
            with self.subTest(case=before_name):
                b_txt = (BENCH_DIR / before_name).read_text(encoding="utf-8")
                a_txt = (BENCH_DIR / after_name).read_text(encoding="utf-8")
                b_rep = analyze_text(b_txt, preset=preset, lock_terms=lock_terms)
                a_rep = analyze_text(a_txt, preset=preset, lock_terms=lock_terms)

                self.assertEqual(b_rep["language"], expected_lang)
                self.assertEqual(a_rep["language"], expected_lang)
                self.assertTrue(
                    b_rep["ai_risk_score"] >= 46.0 or b_rep["over_humanization_score"] >= 46.0,
                    f"{before_name} should trigger FAIL: {b_rep}",
                )
                self.assertLessEqual(a_rep["ai_risk_score"], 25.0, f"{after_name} ai_risk too high: {a_rep}")
                self.assertLessEqual(a_rep["over_humanization_score"], 25.0, f"{after_name} greasy too high: {a_rep}")
                self.assertTrue(a_rep["verdict"].startswith("PASS"), f"{after_name} verdict={a_rep['verdict']}")

    def test_v31_self_trained_benchmarks_and_fact_term_lock(self) -> None:
        trained_cases = [
            ("zh_deepseek_essay_before.md", "zh_deepseek_essay_after.md", "essay", "zh", ["Agent", "RAG", "Token", "SLA"], 35.0),
            ("en_stealth_tech_before.md", "en_stealth_tech_after.md", "tech", "en", ["MCP", "stdio", "JSON-RPC", "p99"], 46.0),
            ("en_academic_before.md", "en_academic_after.md", "academic", "en", ["ResNet-50", "ablation", "F1-score", "baseline"], 46.0),
        ]
        for b_name, a_name, preset, expected_lang, terms, min_before in trained_cases:
            with self.subTest(trained_case=b_name):
                b_txt = (BENCH_DIR / b_name).read_text(encoding="utf-8")
                a_txt = (BENCH_DIR / a_name).read_text(encoding="utf-8")
                b_rep = analyze_text(b_txt, preset=preset, lock_terms=terms)
                a_rep = analyze_text(a_txt, preset=preset, lock_terms=terms)
                cmp_res = compare_reports(b_rep, a_rep, before_text=b_txt, after_text=a_txt)

                self.assertEqual(b_rep["language"], expected_lang)
                self.assertEqual(a_rep["language"], expected_lang)
                self.assertGreaterEqual(b_rep["ai_risk_score"], min_before, f"{b_name} too low: {b_rep}")
                self.assertLessEqual(a_rep["ai_risk_score"], 25.0, f"{a_name} too high: {a_rep}")
                self.assertLessEqual(a_rep["over_humanization_score"], 25.0)
                self.assertTrue(a_rep["verdict"].startswith("PASS"))
                self.assertTrue(cmp_res["fact_lock"]["passed"], f"Fact-Lock failed on {a_name}: {cmp_res['fact_lock']}")
                self.assertFalse(cmp_res["fact_lock"]["has_added_numbers"], f"Added numbers in {a_name}: {cmp_res['fact_lock']}")
                self.assertTrue(cmp_res["term_lock"]["passed"], f"Term-Lock failed on {a_name}")

    def test_pure_human_controls_have_zero_false_positives(self) -> None:
        for fname, preset, lang in [
            ("human_control_zh.md", "essay", "zh"),
            ("human_control_en.md", "essay", "en"),
        ]:
            with self.subTest(control=fname):
                txt = (BENCH_DIR / fname).read_text(encoding="utf-8")
                rep = analyze_text(txt, preset=preset)
                self.assertEqual(rep["language"], lang)
                self.assertLessEqual(rep["ai_risk_score"], 25.0, f"False positive on {fname}: {rep}")
                self.assertLessEqual(rep["over_humanization_score"], 20.0)
                self.assertTrue(rep["verdict"].startswith("PASS"))


class TestV2GuardrailsAndCalibration(unittest.TestCase):
    def test_neutral_syntax_template_tolerance_prevents_false_positive(self) -> None:
        single_use = "这个决定从来不是一时冲动，而是看清了长期维护成本。上周五我把旧脚本直接删了。"
        rep_single = analyze_text(single_use, preset="essay")
        self.assertEqual(rep_single["dimensions"]["syntax_template"], 0.0)

        repeated = (
            "这不是效率问题，而是态度问题。这不是技术问题，而是认知问题。这不是局部问题，而是全局问题。"
        )
        rep_rep = analyze_text(repeated, preset="essay")
        self.assertGreater(rep_rep["dimensions"]["syntax_template"], 30.0)

    def test_two_way_vagueness_catches_fluff_with_token_numbers(self) -> None:
        fluffy = (
            "在2026年，企业需要以生态和格局为抓手，打造全链路闭环机制，"
            "在多维度层面重构价值体系与协同效能，释放潜能并把握趋势，实现100%优化升级。"
        )
        rep = analyze_text(fluffy, preset="essay")
        self.assertGreaterEqual(rep["dimensions"]["abstract_vagueness"], 40.0)

    def test_over_humanization_guard_catches_greasy_and_academic_exclaims(self) -> None:
        greasy = "家人们谁懂啊！！✨ 绝绝子 yyds！！这波直接原地封神！！🔥💡 建议收藏闭眼冲！！"
        rep = analyze_text(greasy, preset="social")
        self.assertGreater(rep["over_humanization_score"], 45.0)
        self.assertIn("Over-humanized", rep["verdict"])

        acad_exclaim = "我们在 1,200 张焊缝图像上开展了消融实验，F1分数提升了 3.8%！实验结果太惊艳了！"
        rep_acad = analyze_text(acad_exclaim, preset="academic")
        self.assertGreater(rep_acad["over_humanization_score"], 25.0)

    def test_fact_lock_and_term_lock_detect_missing_and_added_facts(self) -> None:
        before = "表有 380 万行，在 v2.1.0 下通过 `LIKE '%x%'` 耗时 4.2 秒，使用 注意力机制 与 消融实验。"
        after_bad = "表有很多行，耗时 99.9% 很快，使用 注意力机制。"
        b_rep = analyze_text(before, preset="tech", lock_terms=["注意力机制", "消融实验"])
        a_rep = analyze_text(after_bad, preset="tech", lock_terms=["注意力机制", "消融实验"])
        cmp_res = compare_reports(b_rep, a_rep, before_text=before, after_text=after_bad)

        self.assertFalse(cmp_res["fact_lock"]["passed"])
        self.assertIn("380", cmp_res["fact_lock"]["missing"]["numbers"])
        self.assertIn("v2.1.0", cmp_res["fact_lock"]["missing"]["versions"])
        self.assertIn("LIKE '%x%'", cmp_res["fact_lock"]["missing"]["inline_code"])
        self.assertIn("99.9%", cmp_res["fact_lock"]["added"]["numbers"])
        self.assertFalse(cmp_res["term_lock"]["passed"])
        self.assertIn("消融实验", cmp_res["term_lock"]["missing_terms"])

    def test_gen2_stealth_ai_patterns_detected(self) -> None:
        stealth_sample = (BENCH_DIR / "zh_stealth_ai_before.md").read_text(encoding="utf-8")
        rep = analyze_text(stealth_sample, preset="essay")
        self.assertGreaterEqual(rep["ai_risk_score"], 46.0)
        flags_joined = " ".join(rep["structure_flags"])
        self.assertIn("段首承上启下八股化", flags_joined)
        self.assertIn("贴标式人设打卡", flags_joined)
        self.assertIn("段末连环警句定调", flags_joined)

    def test_cli_compare_json_output_includes_v2_fields(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "audit.py"),
                "--compare",
                str(BENCH_DIR / "zh_academic_before.md"),
                str(BENCH_DIR / "zh_academic_after.md"),
                "--preset",
                "academic",
                "--lock-terms",
                "注意力机制,消融实验,F1分数,基线模型",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertIn("fact_lock", data)
        self.assertIn("term_lock", data)
        self.assertTrue(data["term_lock"]["passed"])
        self.assertLessEqual(data["after_score"], 25.0)
        self.assertEqual(data["after_over_humanization"], 0.0)


class TestVoiceExtractV2(unittest.TestCase):
    def test_extract_profile_uses_discourse_markers_and_exemplars_no_gibberish_slices(self) -> None:
        samples = [
            (BENCH_DIR / "zh_tech_blog_after.md").read_text(encoding="utf-8"),
            (BENCH_DIR / "zh_essay_after.md").read_text(encoding="utf-8"),
            (BENCH_DIR / "human_control_zh.md").read_text(encoding="utf-8"),
        ]
        profile = extract_voice_profile(samples, name="Test Author v2")
        self.assertNotIn("recurring_terms", profile)
        self.assertTrue(profile["discourse_markers"])
        self.assertGreaterEqual(len(profile["style_exemplars"]), 2)

        md = render_profile_markdown(profile)
        self.assertIn("原句风格锚点", md)
        self.assertIn("连接与语气习惯", md)
        self.assertNotIn("高频语境词参考", md)
        self.assertNotIn(" CODE ", md)

    def test_cli_voice_extract_writes_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "voice.md"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "voice_extract.py"),
                    str(BENCH_DIR / "zh_tech_blog_after.md"),
                    str(BENCH_DIR / "zh_essay_after.md"),
                    "--name",
                    "Demo Voice",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            self.assertTrue(out_file.is_file())
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("# Voice Profile: Demo Voice", content)
            self.assertIn("Saved voice profile", proc.stdout)


if __name__ == "__main__":
    unittest.main()
