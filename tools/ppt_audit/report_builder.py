#!/usr/bin/env python3
"""
report_builder.py — Render PPTX audit findings and strengths into structured
Markdown reports and concise CLI summaries.
"""

from __future__ import annotations

from typing import Any


def _esc_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def render_ppt_markdown_report(evaluation: dict[str, Any]) -> str:
    """Render full Markdown report with '页码—问题或亮点—影响依据—可执行建议' tables."""
    dims = evaluation.get("dimensions") or {}
    render_info = evaluation.get("render_info") or {}
    if render_info.get("used"):
        render_line = f"已启用真实像素渲染（引擎 `{render_info.get('backend')}`，共分析 {render_info.get('slides_rendered', 0)} 页）"
    elif render_info.get("requested"):
        render_line = f"已降级为结构分析（原因：{render_info.get('degraded_reason') or '环境不可用'}）"
    else:
        render_line = "快速结构分析模式（可加 `--render` 开启像素画面质感诊断）"

    lines: list[str] = [
        f"# Human-Voice PPT 诊断报告",
        "",
        f"- **文件**：`{evaluation.get('file', '')}`",
        f"- **总页数**：`{evaluation.get('slide_count', 0)}` 页",
        f"- **综合结论**：`{evaluation.get('verdict', 'N/A')}`（综合健康分 `{evaluation.get('overall_score', 0.0)} / 100`）",
        f"- **分项得分**：内容与层级 `{dims.get('content_clarity', 0.0)}` | 叙事弧线 `{dims.get('narrative_arc', 0.0)}` | 画面质感与版式 `{dims.get('visual_texture', 0.0)}`",
        f"- **视觉渲染模式**：{render_line}",
        "",
    ]

    findings = evaluation.get("findings") or []
    lines.append(f"## 一、问题诊断与修改依据（共 {len(findings)} 项）")
    if findings:
        lines.append("| 页码 | 级别/类别 | 问题 | 影响依据 | 可执行建议 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for item in findings:
            lines.append(
                f"| {_esc_cell(item['slide'])} | `{item['severity']}/{item['category']}` "
                f"| {_esc_cell(item['title'])} | {_esc_cell(item['impact_basis'])} "
                f"| {_esc_cell(item['actionable_advice'])} |"
            )
    else:
        lines.append("- 未检出显著内容、叙事或版式异常。")

    strengths = evaluation.get("strengths") or []
    lines.append("")
    lines.append(f"## 二、优点与优化复用建议（共 {len(strengths)} 项）")
    if strengths:
        lines.append("| 页码 | 类别 | 亮点 | 影响依据 | 可执行建议 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for item in strengths:
            lines.append(
                f"| {_esc_cell(item['slide'])} | `{item['category']}` "
                f"| {_esc_cell(item['title'])} | {_esc_cell(item['impact_basis'])} "
                f"| {_esc_cell(item['actionable_advice'])} |"
            )
    else:
        lines.append("- 建议先修复高优先级版式/密度问题后再沉淀模板页。")

    slides_summary = evaluation.get("slides_summary") or []
    if slides_summary:
        lines.append("")
        lines.append("## 三、逐页基础指标概览")
        lines.append("| 页码 | 标题 | 正文词数 | 要点数 | 留白估计 | 字体数 | 问题数 |")
        lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: |")
        for s in slides_summary:
            lines.append(
                f"| 第{s['slide_number']}页 | {_esc_cell(s['title'])} | {s['body_tokens']} "
                f"| {s['bullet_count']} | {s['whitespace_pct']}% | {s['font_count']} | {s['issue_count']} |"
            )

    return "\n".join(lines)


def format_ppt_cli_summary(evaluation: dict[str, Any]) -> str:
    """Compact plain-text summary for `hv.py ppt` CLI output."""
    dims = evaluation.get("dimensions") or {}
    render_info = evaluation.get("render_info") or {}
    lines = [
        f"=== Human-Voice PPT Audit ({evaluation.get('verdict')} | {evaluation.get('overall_score')}/100 | {evaluation.get('slide_count')} slides) ===",
        (
            f"  Content={dims.get('content_clarity', 0.0)} | "
            f"Narrative={dims.get('narrative_arc', 0.0)} | "
            f"Visual/Layout={dims.get('visual_texture', 0.0)}"
        ),
    ]
    if render_info.get("used"):
        lines.append(
            f"  Pixel Render: ON ({render_info.get('backend')}, {render_info.get('slides_rendered', 0)} slides, "
            f"PixelScore={dims.get('pixel_texture', 'N/A')})"
        )
    elif render_info.get("requested"):
        lines.append(f"  Pixel Render: DEGRADED ({render_info.get('degraded_reason')})")
    findings = evaluation.get("findings") or []
    if findings:
        lines.append(f"  Issues ({len(findings)}):")
        for item in findings:
            lines.append(
                f"    [{item['severity'].upper()}][{item['slide']}] {item['title']}\n"
                f"      依据: {item['impact_basis']}\n"
                f"      建议: {item['actionable_advice']}"
            )
    strengths = evaluation.get("strengths") or []
    if strengths:
        lines.append(f"  Strengths ({len(strengths)}):")
        for item in strengths:
            lines.append(
                f"    [+][{item['slide']}] {item['title']}\n"
                f"      依据: {item['impact_basis']}\n"
                f"      建议: {item['actionable_advice']}"
            )
    return "\n".join(lines)
