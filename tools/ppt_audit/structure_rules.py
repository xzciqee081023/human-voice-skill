#!/usr/bin/env python3
"""
structure_rules.py — Per-slide item diagnostics, deck-level narrative arc checks,
visual/layout anomaly inference, and positive strengths/optimization advice.

Every finding and strength strictly provides:
  - slide            : Page anchor ("第N页" or "全局(共M页)")
  - slide_number     : int (1..N, or 0 for deck-wide)
  - kind             : "issue" | "strength"
  - category         : "content" | "narrative" | "visual" | "layout"
  - severity         : "high" | "mid" | "low" | "positive"
  - title            : Short issue or highlight summary
  - impact_basis     : Evidence + why it impacts comprehension/visual quality
  - actionable_advice: Concrete executable fix or reuse advice
"""

from __future__ import annotations

import re
from typing import Any

GENERIC_TITLE_RE = re.compile(
    r"^(?:概述|简介|背景|总结|目录|内容|介绍|汇报|分析|计划|展望|结语|谢谢|感谢聆听"
    r"|overview|introduction|background|summary|agenda|conclusion|thank\s+you)$",
    re.IGNORECASE,
)

AI_SLIDE_CLICHE_RE = re.compile(
    r"(?:赋能|抓手|闭环|生态|全面提升|行稳致远|核心竞争力|高质量发展|协同增效|降本增效|价值最大化"
    r"|leverage|synergy|holistic|paradigm\s+shift|game-?changer|delve\s+into|unlock\s+potential)",
    re.IGNORECASE,
)

ENDING_CUE_RE = re.compile(
    r"(?:总结|结论|行动|下一步|里程碑|决策|核心要点|落地|排期|感谢|Q&A|takeaway|next\s+steps?|action\s+items?|summary|conclusion)",
    re.IGNORECASE,
)


def _terms(text: str) -> set[str]:
    out: set[str] = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text):
        out.add(w.lower())
    for chunk in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        if len(chunk) == 2:
            out.add(chunk)
        else:
            for i in range(len(chunk) - 1):
                out.add(chunk[i : i + 2])
    return out


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / len(a | b) if inter else 0.0


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return round(max(lo, min(hi, v)), 1)


def _make_item(
    *,
    slide_number: int,
    total_slides: int,
    kind: str,
    category: str,
    severity: str,
    title: str,
    impact_basis: str,
    actionable_advice: str,
) -> dict[str, Any]:
    slide_label = f"第{slide_number}页" if slide_number > 0 else f"全局(共{total_slides}页)"
    return {
        "slide": slide_label,
        "slide_number": slide_number,
        "kind": kind,
        "category": category,
        "severity": severity,
        "title": title,
        "impact_basis": impact_basis,
        "actionable_advice": actionable_advice,
    }


def evaluate_deck(deck: dict[str, Any]) -> dict[str, Any]:
    """Evaluate extracted PPTX deck across content, narrative arc, and visual/layout texture."""
    slides: list[dict[str, Any]] = deck.get("slides") or []
    total = len(slides)

    if total == 0:
        return {
            "file": deck.get("file", ""),
            "slide_count": 0,
            "overall_score": 0.0,
            "verdict": "EMPTY_DECK",
            "dimensions": {
                "content_clarity": 0.0,
                "narrative_arc": 0.0,
                "visual_texture": 0.0,
            },
            "findings": [],
            "strengths": [],
            "slides_summary": [],
        }

    findings: list[dict[str, Any]] = []
    strengths: list[dict[str, Any]] = []

    content_score = 88.0
    narrative_score = 86.0
    visual_score = 88.0

    # Normalize per-slide deductions by deck length so 15-25+ slide real decks
    # aren't linearly penalized down to near-zero by a handful of localized issues.
    per_slide_scale = 1.0 if total <= 5 else (5.0 / float(total)) ** 0.75

    all_deck_fonts: set[str] = set()
    high_density_streak = 0
    max_high_density_streak = 0
    template_like_slides: list[int] = []
    title_norm_map: dict[str, list[int]] = {}
    slides_summary: list[dict[str, Any]] = []

    # =========================================================================
    # 1. Per-slide item, layout & visual texture checks
    # =========================================================================
    for s in slides:
        sn = s["slide_number"]
        title = (s.get("title") or "").strip()
        body_items = s.get("body_items") or []
        body_tokens = int(s.get("body_tokens", 0))
        bullet_count = int(s.get("bullet_count", 0))
        max_box_bullets = int(s.get("max_box_bullets", bullet_count))
        notes = (s.get("notes") or "").strip()
        fonts = s.get("fonts") or []
        all_deck_fonts.update(fonts)

        title_pt = s.get("title_font_pt")
        body_min_pt = s.get("body_font_min_pt")
        body_max_pt = s.get("body_font_max_pt")
        coverage = float(s.get("coverage_ratio", 0.0))
        whitespace = float(s.get("whitespace_ratio", 1.0))
        low_contrast = s.get("low_contrast_pairs") or []
        overlaps = s.get("overlaps") or []
        oob_shapes = s.get("out_of_bounds_shapes") or []
        has_visual = (s.get("image_count", 0) + s.get("table_count", 0) + s.get("chart_count", 0)) > 0

        slide_issues_count = 0

        # --- Content & hierarchy checks ---
        if not title and sn > 1:
            slide_issues_count += 1
            content_score -= 6.0 * per_slide_scale
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="content",
                    severity="mid",
                    title="页面缺少标题，观众无法 3 秒抓住核心结论",
                    impact_basis=f"第{sn}页未检测到标题占位符或顶部标题文本（正文共 {body_tokens} 词），观众必须从头读正文才能猜本页主旨。",
                    actionable_advice=f"为第{sn}页补充 1 句 12~24 字的结论型标题，直接点明本页唯一观点。",
                )
            )
        elif title and GENERIC_TITLE_RE.match(title) and sn not in (1, total):
            slide_issues_count += 1
            content_score -= 4.0 * per_slide_scale
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="content",
                    severity="low",
                    title=f"标题「{title}」过于泛化，未传递观点",
                    impact_basis=f"标题仅标明了栏目名「{title}」而非结论，在汇报/翻页场景下无法支撑快速扫读。",
                    actionable_advice=f"把「{title}」改为“动词+结果/判断”式标题（例如点明核心数据或问题根因）。",
                )
            )

        if title:
            norm_t = re.sub(r"\s+", "", title.lower())
            title_norm_map.setdefault(norm_t, []).append(sn)

        # Text density / bullet crowding (combines total tokens with single-box bullets
        # so multi-card short labels aren't falsely flagged as a prose wall)
        is_text_wall = (
            body_tokens > 180
            or (max_box_bullets > 7 and body_tokens >= 90)
            or (bullet_count > 10 and body_tokens >= 130)
        )
        if is_text_wall:
            slide_issues_count += 1
            content_score -= 9.0 * per_slide_scale
            high_density_streak += 1
            max_high_density_streak = max(max_high_density_streak, high_density_streak)
            note_hint = "且未将详细讲稿移入演讲者备注" if not notes else f"（已有 {s.get('notes_tokens', 0)} 词备注但页面正文仍过满）"
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="content",
                    severity="high",
                    title="单页文字密度过载，呈现 Word 文档化倾向",
                    impact_basis=f"正文共 {body_tokens} 词、{bullet_count} 条要点（单文本框最高 {max_box_bullets} 条）{note_hint}；观众在阅读文字墙时会停止听演讲者口述。",
                    actionable_advice=f"将第{sn}页要点压缩至 3~5 条、总词数控制在 120 词以内，把展开解释移至演讲者备注或拆成 2 页。",
                )
            )
        else:
            high_density_streak = 0

        if sn > 1 and body_tokens >= 60 and not notes:
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="content",
                    severity="low",
                    title="正文信息较多但缺少演讲者备注（Notes）",
                    impact_basis=f"第{sn}页正文 {body_tokens} 词、备注为空，容易导致演讲时照本宣科或把口述内容全塞进页面。",
                    actionable_advice=f"为第{sn}页补充 2~3 句口述过渡与案例备注，同时精简页面上的重复修饰词。",
                )
            )

        # Font size hierarchy
        if body_min_pt is not None and body_min_pt < 12.0:
            slide_issues_count += 1
            visual_score -= 8.0 * per_slide_scale
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="visual",
                    severity="high",
                    title=f"存在过小字号（{body_min_pt}pt），后排或会议投屏难以辨认",
                    impact_basis=f"检测到最小正文字号仅 {body_min_pt}pt（低于 12pt 安全底线），推测是为了硬塞超量文字而被迫缩小字号。",
                    actionable_advice=f"将第{sn}页正文字号提升至 14~18pt，同步删减冗余字句或拆分页面。",
                )
            )

        if title_pt is not None and body_max_pt is not None and (title_pt - body_max_pt) < 4.0:
            slide_issues_count += 1
            visual_score -= 5.0 * per_slide_scale
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="visual",
                    severity="mid",
                    title=f"标题与正文字号层级不拉开（标题 {title_pt}pt vs 正文 {body_max_pt}pt）",
                    impact_basis=f"标题与最大正文仅差 {round(title_pt - body_max_pt, 1)}pt（建议 >= 6pt），视觉主次扁平，扫读时不易区分标题与要点。",
                    actionable_advice=f"将第{sn}页标题字号调整至 24~32pt 并加粗，正文统一控制在 14~18pt。",
                )
            )

        # --- Visual texture & layout anomaly inference ---
        if low_contrast:
            slide_issues_count += 1
            visual_score -= 10.0 * per_slide_scale
            worst = min(low_contrast, key=lambda x: x["ratio"])
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="visual",
                    severity="high",
                    title=f"配色对比度失衡（最低仅 {worst['ratio']}:1）",
                    impact_basis=(
                        f"文字色 {worst['fg']} 与背景色 {worst['bg']} 对比度仅 {worst['ratio']}:1（低于 3.0 投影可读底线，样本：「{worst['sample']}」）；"
                        "推测制作时直接更换了浅色/深色背景模板，却未同步调整文字色，投影环境下会严重发灰看不清。"
                    ),
                    actionable_advice=f"将第{sn}页低对比度文字改为高对比色（浅底用 #1F2937/#111827，深底用 #FFFFFF），确保对比度 >= 4.5:1。",
                )
            )

        if len(fonts) > 2:
            slide_issues_count += 1
            visual_score -= 7.0 * per_slide_scale
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="visual",
                    severity="mid",
                    title=f"单页字体混用（共 {len(fonts)} 种字体），出现拼贴杂乱感",
                    impact_basis=f"第{sn}页混用了 {', '.join(fonts[:5])}；推测直接从多份文档或网页复制粘贴未清除格式，破坏页面整体质感。",
                    actionable_advice=f"将第{sn}页统一收口为 1 套主字体（如微软雅黑/思源黑体 + 1 种英文/数字无衬线体）。",
                )
            )

        if coverage > 0.78:
            slide_issues_count += 1
            visual_score -= 7.0 * per_slide_scale
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="layout",
                    severity="mid",
                    title=f"画面留白不足（内容覆盖率 {int(round(coverage * 100))}%，留白仅 {int(round(whitespace * 100))}%）",
                    impact_basis=f"版面元素并集覆盖率达 {int(round(coverage * 100))}%（建议 <= 70%），四周与区块间缺乏呼吸空间，视觉压迫感强。",
                    actionable_advice=f"收缩第{sn}页文本框边距并精简次要信息，保证四周与区块间留出至少 25%~30% 留白。",
                )
            )

        if overlaps:
            slide_issues_count += 1
            visual_score -= 10.0 * per_slide_scale
            top_ov = max(overlaps, key=lambda x: x["overlap_ratio"])
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="layout",
                    severity="high",
                    title=f"检测到元素重叠/图文错位（重叠率 {int(round(top_ov['overlap_ratio'] * 100))}%）",
                    impact_basis=(
                        f"「{top_ov['shape_a']}({top_ov['kind_a']})」与「{top_ov['shape_b']}({top_ov['kind_b']})」区域重叠达 "
                        f"{int(round(top_ov['overlap_ratio'] * 100))}%；推测是不同宽屏比例切换、模板硬套或文本框自动撑高导致遮挡。"
                    ),
                    actionable_advice=f"打开第{sn}页重新对齐两处元素（改为左右分栏或上下分区），确保图片与文本框边界完全分离。",
                )
            )

        if oob_shapes:
            slide_issues_count += 1
            visual_score -= 6.0 * per_slide_scale
            findings.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    category="layout",
                    severity="mid",
                    title="存在元素超出画布边界（越界裁切风险）",
                    impact_basis=f"元素 {', '.join(oob_shapes[:3])} 坐标超出幻灯片边界，导出 PDF 或全屏播放时可能被截断。",
                    actionable_advice=f"将第{sn}页越界元素向画布内收缩至少 0.3 英寸安全边距。",
                )
            )

        # AI template-collage signature detection per slide
        cliche_hits = AI_SLIDE_CLICHE_RE.findall(title + " " + " ".join(body_items))
        if bullet_count >= 3 and not has_visual and len(cliche_hits) >= 2:
            template_like_slides.append(sn)

        # --- Positive strength recognition per slide ---
        if (
            slide_issues_count == 0
            and title
            and 0.18 <= whitespace <= 0.75
            and (body_tokens <= 140)
            and not low_contrast
            and not overlaps
            and (title_pt is None or body_max_pt is None or (title_pt - body_max_pt) >= 6.0)
        ):
            visual_bonus = "并配合图文/图表直观呈现" if has_visual else "信息克制、重点突出"
            strengths.append(
                _make_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="strength",
                    category="visual" if has_visual else "layout",
                    severity="positive",
                    title=f"版式呼吸感与信息密度控制良好（留白 {int(round(whitespace * 100))}%）",
                    impact_basis=f"第{sn}页标题清晰、正文仅 {body_tokens} 词、无重叠与低对比度问题，{visual_bonus}，适合现场快速扫读。",
                    actionable_advice=f"保留第{sn}页的留白比例与字号层级，可将其版式作为其余高密度页面的重排基准母版。",
                )
            )

        slides_summary.append(
            {
                "slide_number": sn,
                "title": title or "(无标题)",
                "body_tokens": body_tokens,
                "bullet_count": bullet_count,
                "whitespace_pct": int(round(whitespace * 100)),
                "font_count": len(fonts),
                "issue_count": slide_issues_count,
            }
        )

    # =========================================================================
    # 2. Deck-wide narrative arc, repetition, and AI collage texture checks
    # =========================================================================
    if len(all_deck_fonts) > 3:
        visual_score -= 7.0
        findings.append(
            _make_item(
                slide_number=0,
                total_slides=total,
                kind="issue",
                category="visual",
                severity="mid",
                title=f"全套 PPT 字体种类过多（共 {len(all_deck_fonts)} 种），缺乏统一视觉规范",
                impact_basis=f"全套检测到字体：{', '.join(sorted(all_deck_fonts)[:6])}；推测由多人拼接或直接套用多套网络模板合成。",
                actionable_advice="在幻灯片母版中锁定 1 种中文主字体 + 1 种英文/数字字体，使用“替换字体”功能一键统一全套。",
            )
        )

    # Duplicate titles across slides
    for norm_t, pages in title_norm_map.items():
        if len(pages) >= 2 and norm_t:
            narrative_score -= 8.0 * per_slide_scale
            page_str = "、".join(f"第{p}页" for p in pages)
            findings.append(
                _make_item(
                    slide_number=pages[1],
                    total_slides=total,
                    kind="issue",
                    category="narrative",
                    severity="mid",
                    title=f"跨页标题重复（{page_str}）",
                    impact_basis=f"{page_str} 使用了完全相同的标题，观众难以判断后续页是补充论据还是重复车轱辘话。",
                    actionable_advice=f"保留首处标题或拆分为递进式小标题（如“现状数据”→“根因定位”→“行动方案”）。",
                )
            )

    # Adjacent slide body redundancy
    for idx in range(1, total):
        prev_txt = " ".join(slides[idx - 1].get("body_items") or [])
        curr_txt = " ".join(slides[idx].get("body_items") or [])
        if prev_txt and curr_txt:
            sim = _jaccard(_terms(prev_txt), _terms(curr_txt))
            if sim >= 0.55:
                narrative_score -= 8.0 * per_slide_scale
                findings.append(
                    _make_item(
                        slide_number=idx + 1,
                        total_slides=total,
                        kind="issue",
                        category="narrative",
                        severity="mid",
                        title=f"第{idx}页与第{idx + 1}页正文高度雷同（相似度 {int(round(sim * 100))}%）",
                        impact_basis=f"相邻两页词汇重叠率达 {int(round(sim * 100))}%，造成叙事原地踏步与冗余感。",
                        actionable_advice=f"合并第{idx}页与第{idx + 1}页的重复表述，或明确区分“前页摆事实、后页给方案”。",
                    )
                )

    # Consecutive high-density wall streak
    if max_high_density_streak >= 2:
        narrative_score -= 10.0
        findings.append(
            _make_item(
                slide_number=0,
                total_slides=total,
                kind="issue",
                category="narrative",
                severity="high",
                title=f"连续 {max_high_density_streak} 页高密度文字墙，叙事节奏缺少呼吸缓冲",
                impact_basis=f"全套出现连续 {max_high_density_streak} 页正文超载且未插入过渡页或图表页，观众注意力会在第 2 页后明显掉线。",
                actionable_advice="在密集论证之间插入 1 页章节过渡页或单图/关键数字聚焦页，制造“密—疏—密”的节奏起伏。",
            )
        )

    # AI template collage pattern
    if len(template_like_slides) >= 2:
        visual_score -= 10.0
        narrative_score -= 8.0
        pg_list = "、".join(f"第{p}页" for p in template_like_slides[:5])
        findings.append(
            _make_item(
                slide_number=template_like_slides[0],
                total_slides=total,
                kind="issue",
                category="visual",
                severity="high",
                title=f"多页呈现 AI 模板化拼贴感（{pg_list}）",
                impact_basis=f"{pg_list} 均表现为“纯文字等长要点列表 + 无图表/配图 + 高频空泛套话词”，推测由 AI 大纲直接一键生成未做视觉重排与事实落地。",
                actionable_advice="打破单一要点列表结构：将其中 1~2 页改为“左侧核心数据/对比图 + 右侧 2 句结论”，并把抽象套话替换为真实项目数字。",
            )
        )

    # Narrative arc completeness & opening-ending echo
    if total >= 3:
        first_slide = slides[0]
        last_slide = slides[-1]
        open_terms = _terms((first_slide.get("title") or "") + " " + " ".join(first_slide.get("body_items") or []))
        end_text = (last_slide.get("title") or "") + " " + " ".join(last_slide.get("body_items") or [])
        end_terms = _terms(end_text)
        has_end_cue = bool(ENDING_CUE_RE.search(end_text))
        echo = _jaccard(open_terms, end_terms)

        if echo == 0.0 and not has_end_cue:
            narrative_score -= 10.0
            findings.append(
                _make_item(
                    slide_number=total,
                    total_slides=total,
                    kind="issue",
                    category="narrative",
                    severity="mid",
                    title="末页缺少明确收束与开篇主题呼应",
                    impact_basis=f"第{total}页既未包含行动项/结论收束信号，也与第1页核心主题词无重叠，整套 PPT 显得虎头蛇尾。",
                    actionable_advice=f"在第{total}页明确列出 2~3 条可执行下一步/决策项，并回扣第1页提出的核心目标。",
                )
            )
        else:
            narrative_score += 6.0
            strengths.append(
                _make_item(
                    slide_number=total,
                    total_slides=total,
                    kind="strength",
                    category="narrative",
                    severity="positive",
                    title="整套叙事具备收束落点与首尾呼应",
                    impact_basis=f"第{total}页包含明确的收束信号或与开篇核心词呼应（重叠率 {int(round(echo * 100))}%），完整闭环了整套汇报主线。",
                    actionable_advice="保留末页的结论/行动项收束结构，若需进一步提升说服力，可在末页注明责任人或时间节点。",
                )
            )

    dims = {
        "content_clarity": _clamp(content_score),
        "narrative_arc": _clamp(narrative_score),
        "visual_texture": _clamp(visual_score),
    }
    overall = round(
        dims["content_clarity"] * 0.35 + dims["narrative_arc"] * 0.30 + dims["visual_texture"] * 0.35,
        1,
    )

    if overall >= 80.0 and not any(f["severity"] == "high" for f in findings):
        verdict = "READY_TO_PRESENT"
    elif overall >= 60.0:
        verdict = "NEEDS_POLISH"
    else:
        verdict = "NEEDS_REDESIGN"

    sev_rank = {"high": 0, "mid": 1, "low": 2}
    findings.sort(key=lambda x: (sev_rank.get(x["severity"], 3), x["slide_number"]))

    return {
        "file": deck.get("file", ""),
        "slide_count": total,
        "overall_score": overall,
        "verdict": verdict,
        "dimensions": dims,
        "findings": findings,
        "strengths": strengths,
        "slides_summary": slides_summary,
    }
