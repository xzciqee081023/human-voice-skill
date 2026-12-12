#!/usr/bin/env python3
"""v3.2 regression & adversarial tests: parser fixes, Fact/Term-Lock hardening, anti-CV-hacking, and CN/EN Gen-2 stealth."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "skills" / "human-voice" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from audit import analyze_text, check_term_lock, compute_fact_lock  # noqa: E402
from text_utils import extract_fact_tokens, extract_prose_structure, split_sentences  # noqa: E402


class TestV32ParserAndFactLock(unittest.TestCase):
    def test_academic_abbreviations_and_ellipsis_not_split(self) -> None:
        sents = split_sentences("Smith et al. (2023) proposed a new method. See Sec. 3.1 and Tab. 2 for details.")
        self.assertEqual(len(sents), 2)
        sents2 = split_sentences("Wait... did audit.py really return 0.0 on that file? Yes, it did.")
        self.assertEqual(len(sents2), 2)

    def test_zh_closing_quote_stays_attached(self) -> None:
        sents = split_sentences("他说：“这个方案不行。”接着转身离开了会议室。")
        self.assertEqual(len(sents), 2)
        self.assertTrue(sents[0].endswith("。”"))
        self.assertFalse(sents[1].startswith("”"))

    def test_markdown_table_and_latex_excluded_from_prose(self) -> None:
        md = (
            "下面是对比数据。\n\n"
            "| 模型 | 得分 | 耗时 |\n"
            "| --- | --- | --- |\n"
            "| A | 91.2 | 12ms |\n\n"
            "$$\n\\mathcal{L} = \\frac{1}{N} \\sum y_i^2\n$$\n\n"
            "结论很明确。"
        )
        _, sents, _ = extract_prose_structure(md)
        self.assertEqual(len(sents), 2)

    def test_multiline_paragraph_tracks_exact_line_number(self) -> None:
        txt = "第一行是完全正常的陈述句。\n第二行是继续说明的句子。\n第三行突然出现值得注意的是这个高危套话词。"
        rep = analyze_text(txt)
        self.assertTrue(rep["top_findings"])
        self.assertEqual(rep["top_findings"][0]["line"], 3)

    def test_quantity_sign_cannot_consume_the_first_digit(self) -> None:
        text = "420 ms, 110 ms, 10MB, 380万, 12s, -15ms, ±50ms, +30ms"
        self.assertEqual(
            extract_fact_tokens(text)["quantities"],
            {"420ms", "110ms", "10mb", "380万", "12s", "-15ms", "±50ms", "30ms"},
        )

    def test_fact_lock_catches_sign_unit_date_and_codeblock_mutations(self) -> None:
        # Sign flip
        fl_sign = compute_fact_lock("同比变化 -15%。", "同比变化 +15%。")
        self.assertFalse(fl_sign["passed"])
        # Unit swap
        fl_unit = compute_fact_lock("延迟 500ms，内存 10MB。", "延迟 500s，内存 10GB。")
        self.assertFalse(fl_unit["passed"])
        # English month mutation
        fl_month = compute_fact_lock("Effective March 15, 2026.", "Effective April 15, 2026.")
        self.assertFalse(fl_month["passed"])
        # Code block mutation
        fl_code = compute_fact_lock("```python\nx = 30\n```", "```python\nx = 300\n```")
        self.assertFalse(fl_code["passed"])
        # Legitimate date shortening should NOT false-fail on year number
        fl_ok = compute_fact_lock("于 2025年12月1日 实施。", "于 12月1日 实施。")
        self.assertTrue(fl_ok["passed"])

    def test_term_lock_word_boundary_prevents_substring_collision(self) -> None:
        tl = check_term_lock("We built a DRAG-and-drop workflow.", ["RAG"])
        self.assertFalse(tl["passed"])
        self.assertIn("RAG", tl["missing_terms"])
        tl_ci = check_term_lock("The workflow lets an agent invoke tools.", ["Agent"])
        self.assertTrue(tl_ci["passed"])


class TestV32StealthAndDomainCalibration(unittest.TestCase):
    def test_domain_terms_and_literal_ceiling_not_false_positive(self) -> None:
        physics = (
            "在孤立热力学系统中，自发过程总是朝着熵增方向演化，直至达到最大熵的平衡态。"
            "为了抵消环境热扰动，我们采用了 PID 闭环反馈控制器，采样周期设为 50ms，使炉体温度波动维持在 ±0.05K 以内。"
            "当碳化硅粉体平均颗粒度从 15μm 降至 2.5μm 时，抗弯强度提升了 28.6%。"
        )
        rep = analyze_text(physics, preset="academic")
        self.assertLessEqual(rep["ai_risk_score"], 25.0)

        renovation = (
            "装完房子最后悔的一件事：听了工长的话在客厅做了复杂吊顶。"
            "现在层高硬生生压掉 22 厘米，晚上开灯总觉得天花板快贴到脑门上了！"
        )
        rep_ren = analyze_text(renovation, preset="social")
        self.assertEqual(rep_ren["over_humanization_score"], 0.0)

    def test_catches_cv_hacking_and_en_claude_stealth(self) -> None:
        cv_hacked = (
            "真的吗？\n\n"
            "很多企业在推进数字化转型的过程中，往往把注意力集中在采购先进软件系统上，却忽略了组织内部协作流程的同步调整。"
            "当原有考核方式与新工具目标发生冲突时，员工在日常工作中就会产生明显的抵触情绪，最终导致系统沦为流于形式的打卡工具。\n\n"
            "没错。\n\n"
            "真正能够产生长期价值的变革，通常需要管理层先从一线业务场景出发，理清数据流转中的真实痛点，再逐步引入匹配的自动化能力。"
            "只有让基层使用者切实感受到工作负担的减轻，新工具才能在组织内部自然生长起来，而不是依靠行政命令强行推着走。\n\n"
            "就这么简单。"
        )
        rep = analyze_text(cv_hacked, preset="essay")
        self.assertTrue(rep["rhythm"]["cv_hacked"])
        self.assertGreater(rep["ai_risk_score"], 25.0)

        en_claude = (
            "It's tempting to think that better tools automatically produce better thinking. "
            "In practice, though, the opposite often happens. "
            "The uncomfortable truth is that friction is doing more work than we give it credit for. "
            "That's the quiet irony of modern productivity software: the smoother it makes capturing information, "
            "the easier it becomes to mistake collecting for thinking."
        )
        rep_en = analyze_text(en_claude, preset="essay")
        self.assertGreater(rep_en["ai_risk_score"], 25.0)

    def test_catches_modern_xhs_and_linkedin_greasy_prose(self) -> None:
        xhs = "宝子们听劝！租房买洗衣机一定要避雷，全是我花钱买来的血泪教训，一整个爱住，按头安利这套避坑清单，亲测有效！"
        self.assertGreater(analyze_text(xhs, preset="social")["over_humanization_score"], 25.0)

        linkedin = "Unpopular opinion: Most startups have a distribution problem. Read that again. Here's the brutal truth: your 10x feature means nothing. Hot take, agree? Drop your thoughts below."
        self.assertGreater(analyze_text(linkedin, preset="social")["over_humanization_score"], 25.0)


if __name__ == "__main__":
    unittest.main()
