#!/usr/bin/env python3
"""Unit tests for Stage 2 PPT audit (tools/ppt_audit/ and `hv.py ppt`)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

try:
    from PIL import Image, ImageDraw
    HAS_PIL = True
except ImportError:
    Image = ImageDraw = None  # type: ignore[assignment]
    HAS_PIL = False

try:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    HAS_PPTX = True
except ImportError:
    Presentation = RGBColor = Inches = Pt = None  # type: ignore[assignment]
    HAS_PPTX = False

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_pages import PY_SOURCES, build_pages_bundle  # noqa: E402
from tools.inspector_server import create_server  # noqa: E402
from tools.ppt_audit import audit_pptx, evaluate_rendered_slides, extract_deck  # noqa: E402


def _build_problematic_deck(path: Path) -> None:
    """Dynamically construct a .pptx exhibiting content, narrative, visual, and layout issues."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank)
    tb = s1.shapes.add_textbox(Inches(1.0), Inches(1.0), Inches(10.0), Inches(1.5))
    p = tb.text_frame.paragraphs[0]
    r = p.add_run()
    r.text = "企业数字化转型季度汇报"
    r.font.size = Pt(32)
    r.font.name = "Microsoft YaHei"
    r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

    # Slide 2: Dense text wall + tiny font + low contrast + 3 mixed fonts + overlapping box + AI cliches
    s2 = prs.slides.add_slide(blank)
    # Title box
    t2 = s2.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(11.0), Inches(0.8))
    p_t2 = t2.text_frame.paragraphs[0]
    r_t2 = p_t2.add_run()
    r_t2.text = "项目推进方案"
    r_t2.font.size = Pt(18)
    r_t2.font.name = "SimSun"
    r_t2.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

    # Body box with 8 crowded bullets (> 180 tokens), tiny 10pt font, mixed fonts, low contrast gray on white
    b2 = s2.shapes.add_textbox(Inches(0.5), Inches(1.2), Inches(10.5), Inches(5.6))
    tf = b2.text_frame
    bullets = [
        "全面赋能核心业务场景，打通端到端闭环，实现生态协同增效与价值最大化。",
        "依托数字化抓手持续推动高质量发展，打造核心竞争力并确保战略行稳致远。",
        "全面提升跨部门协作效率，构建降本增效的智能化运营体系和标准治理机制。",
        "持续完善数据资产沉淀与指标看板建设，强化业务洞察能力与科学决策水平。",
        "深化平台能力复用，降低各条线重复建设成本，提升项目交付稳定性与响应速度。",
        "建立常态化复盘与考核闭环，确保关键里程碑按期高质量达成并持续迭代优化。",
        "加强复合型人才梯队培养，激发组织活力与创新动能，全面支撑年度经营目标。",
        "统筹推进安全合规与风控体系升级，守牢底线思维，保障核心系统平稳可靠运行。",
    ]
    fonts_cycle = ["SimHei", "Arial", "Calibri"]
    for idx, line in enumerate(bullets):
        para = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        run = para.add_run()
        run.text = line
        run.font.size = Pt(10 if idx == 0 else 16)
        run.font.name = fonts_cycle[idx % len(fonts_cycle)]
        # Very light gray on white background -> contrast ratio < 1.5
        run.font.color.rgb = RGBColor(0xDD, 0xDD, 0xDD) if idx == 0 else RGBColor(0x22, 0x22, 0x22)

    # Overlapping text box deliberately placed over b2 to trigger overlap detection
    ov = s2.shapes.add_textbox(Inches(3.0), Inches(2.5), Inches(5.0), Inches(2.5))
    ov_p = ov.text_frame.paragraphs[0]
    ov_r = ov_p.add_run()
    ov_r.text = "补充浮层注释（遮挡正文）"
    ov_r.font.size = Pt(14)
    ov_r.font.name = "SimHei"

    # Slide 3: Duplicate title + AI cliche list + unrelated ending
    s3 = prs.slides.add_slide(blank)
    t3 = s3.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(11.0), Inches(0.8))
    r_t3 = t3.text_frame.paragraphs[0].add_run()
    r_t3.text = "项目推进方案"
    r_t3.font.size = Pt(24)
    r_t3.font.name = "Times New Roman"

    b3 = s3.shapes.add_textbox(Inches(0.6), Inches(1.4), Inches(10.0), Inches(4.0))
    for idx, line in enumerate(
        [
            "持续赋能外部伙伴生态，打造开放共赢的协同增效抓手。",
            "坚持全面提升服务体验，推动平台业务行稳致远。",
            "以降本增效为核心目标，持续夯实底层架构闭环。",
        ]
    ):
        para = b3.text_frame.paragraphs[0] if idx == 0 else b3.text_frame.add_paragraph()
        run = para.add_run()
        run.text = line
        run.font.size = Pt(16)
        run.font.name = "Times New Roman"

    prs.save(str(path))


def _build_clean_deck(path: Path) -> None:
    """Dynamically construct a clean, well-paced 3-slide .pptx with notes and echo."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    slides_spec = [
        (
            "结算队列积压事故复盘",
            ["核心原因：上游重试间隔由 500ms 降至 50ms", "目标：30 分钟内止血并固化压测底线"],
            "开场直接说明本次事故背景与复盘目标。",
        ),
        (
            "Redis 锁争抢才是真正瓶颈",
            ["MySQL CPU 仅 18%，排除数据库慢查询", "回调 500ms + 20% 抖动后 6 分钟恢复"],
            "口头补充监控截图细节与延迟权衡。",
        ),
        (
            "下一步行动项与结算队列底线",
            ["行动项 1：重试策略上线前必须完成锁竞争压测", "行动项 2：结算队列积压超 2 万自动熔断"],
            "收尾回扣开篇的结算队列目标与明确负责人。",
        ),
    ]

    for title, bullets, note in slides_spec:
        slide = prs.slides.add_slide(blank)
        t_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11.0), Inches(0.9))
        rt = t_box.text_frame.paragraphs[0].add_run()
        rt.text = title
        rt.font.size = Pt(28)
        rt.font.name = "Microsoft YaHei"
        rt.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

        b_box = slide.shapes.add_textbox(Inches(0.8), Inches(2.0), Inches(9.5), Inches(3.2))
        for i, line in enumerate(bullets):
            p = b_box.text_frame.paragraphs[0] if i == 0 else b_box.text_frame.add_paragraph()
            r = p.add_run()
            r.text = line
            r.font.size = Pt(18)
            r.font.name = "Microsoft YaHei"
            r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

        slide.notes_slide.notes_text_frame.text = note

    prs.save(str(path))


@unittest.skipUnless(HAS_PPTX, "Requires optional python-pptx")
class TestPPTAudit(unittest.TestCase):
    def test_problematic_deck_detects_content_narrative_visual_and_layout_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "problematic.pptx"
            _build_problematic_deck(deck_path)
            res = audit_pptx(deck_path)
            ev = res["evaluation"]

            self.assertEqual(ev["slide_count"], 3)
            self.assertLess(ev["overall_score"], 65.0)
            titles = " | ".join(f["title"] for f in ev["findings"])
            self.assertIn("文字密度过载", titles)
            self.assertIn("过小字号", titles)
            self.assertIn("配色对比度失衡", titles)
            self.assertIn("字体混用", titles)
            self.assertIn("元素重叠", titles)
            self.assertIn("跨页标题重复", titles)
            self.assertIn("AI 模板化拼贴感", titles)

            # Verify every finding follows "页码—问题或亮点—影响依据—可执行建议"
            for item in ev["findings"]:
                self.assertTrue(item["slide"])
                self.assertTrue(item["title"])
                self.assertTrue(item["impact_basis"])
                self.assertTrue(item["actionable_advice"])

            md = res["report_markdown"]
            self.assertIn("问题诊断与修改依据", md)
            self.assertIn("| 页码 | 级别/类别 | 问题 | 影响依据 | 可执行建议 |", md)

    def test_clean_deck_emits_strengths_and_high_score(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "clean.pptx"
            _build_clean_deck(deck_path)
            res = audit_pptx(deck_path)
            ev = res["evaluation"]

            self.assertEqual(ev["slide_count"], 3)
            self.assertGreaterEqual(ev["overall_score"], 85.0)
            self.assertEqual(ev["verdict"], "READY_TO_PRESENT")
            self.assertGreaterEqual(len(ev["strengths"]), 2)
            for s in ev["strengths"]:
                self.assertEqual(s["kind"], "strength")
                self.assertTrue(s["slide"])
                self.assertTrue(s["impact_basis"])
                self.assertTrue(s["actionable_advice"])

    def test_hv_cli_ppt_subcommand_json_and_report_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            deck_path = tdir / "sample.pptx"
            report_md = tdir / "ppt_report.md"
            _build_problematic_deck(deck_path)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "hv.py"),
                    "ppt",
                    str(deck_path),
                    "--json",
                    "--report",
                    str(report_md),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["slide_count"], 3)
            self.assertGreaterEqual(len(payload["findings"]), 5)
            self.assertTrue(report_md.is_file())
            self.assertIn("Human-Voice PPT 诊断报告", report_md.read_text(encoding="utf-8"))


class TestPPTCalibrationAndStage3(unittest.TestCase):
    @unittest.skipUnless(HAS_PPTX, "Requires optional python-pptx")
    def test_group_table_cover_kpi_footer_multicard_and_grid_union(self) -> None:
        """Cover all 4 calibration classes from real 18-slide decks without false positives."""
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "calibrated.pptx"
            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            blank = prs.slide_layouts[6]

            # Slide 1: Cover with 11pt top corner badge + 64pt main title + 51pt subtitle
            s1 = prs.slides.add_slide(blank)
            badge = s1.shapes.add_textbox(Inches(0.6), Inches(0.3), Inches(3.0), Inches(0.4))
            rb = badge.text_frame.paragraphs[0].add_run()
            rb.text = "2026 年度汇报"
            rb.font.size = Pt(11)
            rb.font.name = "Microsoft YaHei"
            rb.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

            cover_title = s1.shapes.add_textbox(Inches(1.0), Inches(2.2), Inches(11.0), Inches(1.6))
            rc = cover_title.text_frame.paragraphs[0].add_run()
            rc.text = "智能制造年度总结报告"
            rc.font.size = Pt(64)
            rc.font.name = "Microsoft YaHei"
            rc.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

            cover_sub = s1.shapes.add_textbox(Inches(1.0), Inches(4.0), Inches(10.0), Inches(1.0))
            rs = cover_sub.text_frame.paragraphs[0].add_run()
            rs.text = "核心突破与量产落地"
            rs.font.size = Pt(51)
            rs.font.name = "Microsoft YaHei"
            rs.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
            s1.notes_slide.notes_text_frame.text = "封面开场说明。"

            # Slide 2: GROUP shape + TABLE + 48pt KPI number + 11pt bottom footer
            s2 = prs.slides.add_slide(blank)
            t2 = s2.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(10.0), Inches(0.8))
            rt2 = t2.text_frame.paragraphs[0].add_run()
            rt2.text = "产线良率提升与关键指标"
            rt2.font.size = Pt(28)
            rt2.font.name = "Microsoft YaHei"
            rt2.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

            # Group shape containing a nested textbox (KPI 48pt + label 16pt)
            grp = s2.shapes.add_group_shape()
            g_kpi = grp.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(3.2), Inches(1.6))
            rk = g_kpi.text_frame.paragraphs[0].add_run()
            rk.text = "98.5%"
            rk.font.size = Pt(48)
            rk.font.name = "Microsoft YaHei"
            rk.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)
            p_lbl = g_kpi.text_frame.add_paragraph()
            rl = p_lbl.add_run()
            rl.text = "核心产线直通良率"
            rl.font.size = Pt(16)
            rl.font.name = "Microsoft YaHei"
            rl.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

            # Table with 2x2 cells
            tbl_shape = s2.shapes.add_table(2, 2, Inches(4.5), Inches(1.5), Inches(7.5), Inches(2.2))
            tbl = tbl_shape.table
            cells_data = [["指标", "实测值"], ["良率增幅", "+12.4%"]]
            for r_i, row_vals in enumerate(cells_data):
                for c_i, val in enumerate(row_vals):
                    cell_r = tbl.cell(r_i, c_i).text_frame.paragraphs[0].add_run()
                    cell_r.text = val
                    cell_r.font.size = Pt(16)
                    cell_r.font.name = "Microsoft YaHei"
                    cell_r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

            # 11pt bottom footer should NOT trigger tiny body font warning
            footer = s2.shapes.add_textbox(Inches(0.6), Inches(6.8), Inches(10.0), Inches(0.4))
            rf = footer.text_frame.paragraphs[0].add_run()
            rf.text = "来源：内部MES系统 | 第2页"
            rf.font.size = Pt(11)
            rf.font.name = "Microsoft YaHei"
            rf.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
            s2.notes_slide.notes_text_frame.text = "讲解良率与表格数据。"

            # Slide 3: Multi-card short labels (8 cards x 2 short lines = 16 bullets, < 90 tokens)
            # Should NOT falsely trigger text-wall warning
            s3 = prs.slides.add_slide(blank)
            t3 = s3.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(10.0), Inches(0.8))
            rt3 = t3.text_frame.paragraphs[0].add_run()
            rt3.text = "八大模块收束与智能制造总结"
            rt3.font.size = Pt(28)
            rt3.font.name = "Microsoft YaHei"
            rt3.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
            for idx in range(8):
                col = idx % 4
                row = idx // 4
                card = s3.shapes.add_textbox(
                    Inches(0.6 + col * 3.0),
                    Inches(1.6 + row * 2.2),
                    Inches(2.6),
                    Inches(1.6),
                )
                p1 = card.text_frame.paragraphs[0]
                r1 = p1.add_run()
                r1.text = f"模块{idx + 1}"
                r1.font.size = Pt(16)
                r1.font.name = "Microsoft YaHei"
                r1.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
                p2 = card.text_frame.add_paragraph()
                r2 = p2.add_run()
                r2.text = "已上线"
                r2.font.size = Pt(14)
                r2.font.name = "Microsoft YaHei"
                r2.font.color.rgb = RGBColor(0x37, 0x41, 0x51)
            s3.notes_slide.notes_text_frame.text = "收尾总结模块状态。"

            prs.save(str(deck_path))

            deck = extract_deck(deck_path)
            s1_d, s2_d, s3_d = deck["slides"]

            # 1) Cover 64pt selected as title (not 11pt badge)
            self.assertEqual(s1_d["title"], "智能制造年度总结报告")
            self.assertEqual(s1_d["title_font_pt"], 64.0)

            # 2) GROUP text & TABLE text extracted; KPI 48pt excluded from body_font_max_pt; 11pt footer excluded
            joined_s2 = " ".join(s2_d["body_items"])
            self.assertIn("核心产线直通良率", joined_s2)
            self.assertIn("良率增幅", joined_s2)
            self.assertIn("98.5%", s2_d["kpi_items"])
            self.assertEqual(s2_d["body_font_max_pt"], 16.0)
            self.assertEqual(s2_d["body_font_min_pt"], 16.0)
            self.assertEqual(s2_d["table_count"], 1)

            # 3) Multi-card short labels: max_box_bullets == 2, no text wall
            self.assertEqual(s3_d["max_box_bullets"], 2)
            self.assertLessEqual(s3_d["coverage_ratio"], 0.78)

            res = audit_pptx(deck_path)
            ev = res["evaluation"]
            titles = " | ".join(f["title"] for f in ev["findings"])
            self.assertNotIn("文字密度过载", titles)
            self.assertNotIn("过小字号", titles)
            self.assertNotIn("字号层级不拉开", titles)
            self.assertNotIn("留白不足", titles)

    @unittest.skipUnless(HAS_PPTX, "Requires optional python-pptx")
    def test_18_slide_long_deck_normalized_scoring(self) -> None:
        """An 18-slide deck with 3 localized minor issues should not collapse to a tiny score."""
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "long18.pptx"
            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            blank = prs.slide_layouts[6]

            topics = [
                "网关限流策略切换为令牌桶并降低抖动",
                "对象存储冷热分层迁移节省年度预算",
                "数据库主从同步延迟告警收敛至毫秒级",
                "容器镜像瘦身让冷启动速度翻倍",
                "灰度发布自动回滚机制覆盖核心支付链路",
                "日志采样规则重构减少磁盘写入压力",
                "多活容灾演练验证异地切换耗时达标",
                "缓存击穿防护引入互斥锁与随机过期",
                "前端静态资源接入就近节点加速渲染",
                "权限审计流水实现分钟级异常行为识别",
                "消息队列死信重放工具缩短排障窗口",
                "压测流量录制还原双十一峰值交易模型",
                "链路追踪埋点补齐异步任务上下文",
                "配置中心热更新消除服务重启中断",
                "指标看板统一口径减少跨团队沟通摩擦",
                "值班轮换手册沉淀高频故障处置剧本",
                "第三方接口超时熔断保护核心订单提交",
                "平台可靠性年度目标拆解与责任人排期",
            ]
            for i in range(1, 19):
                slide = prs.slides.add_slide(blank)
                t_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.0), Inches(0.8))
                rt = t_box.text_frame.paragraphs[0].add_run()
                if i == 1:
                    rt.text = "2026 平台可靠性架构升级汇报"
                elif i == 18:
                    rt.text = "总结与下一步平台可靠性行动项"
                elif i in (5, 10, 14):
                    rt.text = "概述"  # 3 localized generic title issues
                else:
                    rt.text = f"阶段 {i} 核心指标实现可量化突破"
                rt.font.size = Pt(28)
                rt.font.name = "Microsoft YaHei"
                rt.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

                b_box = slide.shapes.add_textbox(Inches(0.8), Inches(1.8), Inches(9.5), Inches(3.2))
                rb = b_box.text_frame.paragraphs[0].add_run()
                rb.text = f"{topics[i - 1]}，实测收益提升 {i + 5}%。"
                rb.font.size = Pt(18)
                rb.font.name = "Microsoft YaHei"
                rb.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
                slide.notes_slide.notes_text_frame.text = f"第 {i} 页口述补充。"

            prs.save(str(deck_path))
            ev = audit_pptx(deck_path)["evaluation"]
            self.assertEqual(ev["slide_count"], 18)
            self.assertGreaterEqual(ev["overall_score"], 75.0)

    @unittest.skipUnless(HAS_PIL, "Requires optional Pillow")
    def test_visual_rules_pixel_diagnostics_and_alignment_jitter(self) -> None:
        """Verify Pillow pixel diagnostics catch washed-out, overexposed, edge crowding, jitter, and clean highlights."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Slide 1: Clean high-contrast slide
            im1 = Image.new("RGB", (640, 360), (255, 255, 255))
            d1 = ImageDraw.Draw(im1)
            d1.rectangle([70, 50, 560, 110], fill=(20, 30, 50))
            d1.rectangle([70, 150, 320, 290], fill=(35, 95, 190))
            p1 = tdir / "slide_001.png"
            im1.save(str(p1))

            # Slide 2: Washed-out gray + edge crowding
            im2 = Image.new("RGB", (640, 360), (160, 160, 160))
            d2 = ImageDraw.Draw(im2)
            # Dark border frame right along outer edge -> edge crowding
            d2.rectangle([0, 0, 639, 20], fill=(120, 120, 120))
            d2.rectangle([0, 340, 639, 359], fill=(120, 120, 120))
            d2.rectangle([0, 0, 28, 359], fill=(120, 120, 120))
            d2.rectangle([612, 0, 639, 359], fill=(120, 120, 120))
            p2 = tdir / "slide_002.png"
            im2.save(str(p2))

            # Slide 3: Overexposed near-white
            im3 = Image.new("RGB", (640, 360), (252, 252, 252))
            d3 = ImageDraw.Draw(im3)
            d3.rectangle([100, 100, 400, 200], fill=(230, 230, 230))
            p3 = tdir / "slide_003.png"
            im3.save(str(p3))

            fake_deck = {
                "slide_count": 3,
                "slides": [
                    {"slide_number": 1, "image_count": 0, "shapes": []},
                    {
                        "slide_number": 2,
                        "image_count": 0,
                        "shapes": [
                            {"name": "CardA", "bbox": [0.100, 0.25, 0.45, 0.45]},
                            {"name": "CardB", "bbox": [0.114, 0.50, 0.45, 0.70]},  # 0.014 left jitter
                        ],
                    },
                    {"slide_number": 3, "image_count": 0, "shapes": []},
                ],
            }
            images = [
                {"slide_number": 1, "path": str(p1)},
                {"slide_number": 2, "path": str(p2)},
                {"slide_number": 3, "path": str(p3)},
            ]
            px_res = evaluate_rendered_slides(images, fake_deck)
            titles = " | ".join(f["title"] for f in px_res["findings"])
            self.assertIn("画面发灰", titles)
            self.assertIn("边缘留白不足", titles)
            self.assertIn("对齐抖动", titles)
            self.assertIn("整体过曝发白", titles)
            self.assertGreaterEqual(len(px_res["strengths"]), 1)
            for item in px_res["findings"] + px_res["strengths"]:
                self.assertEqual(item["source"], "pixel_render")
                self.assertTrue(item["slide"] and item["impact_basis"] and item["actionable_advice"])

    @unittest.skipUnless(HAS_PPTX, "Requires optional python-pptx")
    def test_render_graceful_degradation_when_backend_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "clean.pptx"
            _build_clean_deck(deck_path)
            fake_caps = {
                "pptx_available": True,
                "pillow_available": False,
                "pymupdf_available": False,
                "win32com_available": False,
                "libreoffice_available": False,
                "can_render_pixels": False,
                "preferred_backend": None,
            }
            with mock.patch("tools.ppt_audit.renderer.get_render_capabilities", return_value=fake_caps):
                res = audit_pptx(deck_path, render_pixels=True)
            ev = res["evaluation"]
            self.assertTrue(ev["render_info"]["requested"])
            self.assertFalse(ev["render_info"]["used"])
            self.assertIn("降级", ev["render_info"]["degraded_reason"])
            self.assertEqual(ev["slide_count"], 3)

    @unittest.skipUnless(HAS_PPTX, "Requires optional python-pptx")
    def test_hv_cli_ppt_render_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "clean.pptx"
            _build_clean_deck(deck_path)
            proc = subprocess.run(
                [sys.executable, str(ROOT / "hv.py"), "ppt", str(deck_path), "--render", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["slide_count"], 3)
            self.assertTrue(payload["render_info"]["requested"])
            # Either real PowerPoint/LibreOffice render succeeded or gracefully degraded without error
            self.assertTrue(payload["render_info"]["used"] or bool(payload["render_info"]["degraded_reason"]))

    @unittest.skipUnless(HAS_PPTX, "Requires optional python-pptx")
    def test_inspector_server_ppt_endpoints(self) -> None:
        server = create_server("127.0.0.1", 0)
        port = server.server_address[1]
        opener = build_opener(ProxyHandler({}))
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            # 1) GET /api/ppt/capabilities
            with opener.open(f"http://127.0.0.1:{port}/api/ppt/capabilities", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                caps = json.loads(resp.read().decode("utf-8"))
                self.assertIn("pptx_available", caps)
                self.assertIn("can_render_pixels", caps)

            # 2) POST /api/ppt/audit with valid base64 .pptx
            with tempfile.TemporaryDirectory() as tmp:
                deck_path = Path(tmp) / "api_test.pptx"
                _build_clean_deck(deck_path)
                b64 = base64.b64encode(deck_path.read_bytes()).decode("ascii")

            req = Request(
                f"http://127.0.0.1:{port}/api/ppt/audit",
                data=json.dumps(
                    {"filename": "api_test.pptx", "content_base64": b64, "render_pixels": False}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=15) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["evaluation"]["slide_count"], 3)
                self.assertEqual(data["evaluation"]["file"], "api_test.pptx")
                self.assertIn("Human-Voice PPT 诊断报告", data["report_markdown"])

            # 3) Reject non-.pptx filename with 400
            bad_req = Request(
                f"http://127.0.0.1:{port}/api/ppt/audit",
                data=json.dumps({"filename": "evil.txt", "content_base64": "YWJj"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                opener.open(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            t.join(timeout=2)

    def test_build_pages_keeps_8_zero_dep_sources_and_excludes_ppt_audit(self) -> None:
        self.assertEqual(len(PY_SOURCES), 8)
        self.assertFalse(any("ppt_audit" in p for p in PY_SOURCES))
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "_site"
            info = build_pages_bundle(out_dir)
            self.assertFalse(any("ppt_audit" in f for f in info["files"]))
            html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("window.__HV_STATIC_MODE__ = true;", html)
            self.assertIn("discourse-box", html)
            self.assertIn("tab-ppt", html)
            # Original 4 tabs preserved
            for tab_id in ("tab-inspect", "tab-compare", "tab-voice", "tab-integrate"):
                self.assertIn(tab_id, html)


if __name__ == "__main__":
    unittest.main()
