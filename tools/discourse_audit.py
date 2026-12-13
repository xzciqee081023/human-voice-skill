#!/usr/bin/env python3
"""
discourse_audit.py — Zero-dependency discourse-level (macro-structure) auditor.

Evaluates 4 macro dimensions beyond sentence-level AI scoring:
  1. opening_clarity   — Opening hook & core thesis clarity
  2. transition_flow   — Inter-paragraph progression & transition logic
  3. density_rhythm    — Information density ebb & flow across paragraphs
  4. ending_echo       — Conclusion closure & thematic echo with opening

Compatible with both local Python and GitHub Pages + Pyodide (pure stdlib).
"""

from __future__ import annotations

import math
from pathlib import Path
import re
import statistics
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "human-voice" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from text_utils import (  # noqa: E402
    ParagraphItem,
    TOKEN_RE,
    detect_language,
    extract_fact_tokens,
    extract_prose_structure,
)

# --- Discourse-level lexical markers (macro structure, distinct from audit.py) ---

OPENING_CLICHE_RE = re.compile(
    r"(?:随着.{0,18}(?:不断|快速|深入|蓬勃)?(?:发展|演进|普及|推进)"
    r"|在当今.{0,12}(?:时代|社会|背景下)"
    r"|近年来[，,].{0,16}(?:越来越|日益|不断)"
    r"|众所周知|毋庸置疑|毫无疑问"
    r"|\bIn\s+today'?s\s+(?:fast-paced|rapidly\s+evolving|digital|modern)\s+world\b"
    r"|\bWith\s+the\s+rapid\s+development\s+of\b"
    r"|\bIn\s+recent\s+years,\s+there\s+has\s+been\b)",
    re.IGNORECASE,
)

THESIS_SIGNAL_RE = re.compile(
    r"(?:核心(?:问题|结论|判断|观点)是|结论(?:先行|是)|本文(?:认为|讨论|拆解|复盘|聚焦)"
    r"|真正(?:的|导致|决定)|关键在于|直接说结论|先说结论|问题出在|根本原因"
    r"|\b(?:the\s+core\s+(?:issue|claim|takeaway)|in\s+short|the\s+short\s+answer|we\s+found|this\s+(?:post|article|paper)\s+(?:argues|shows|examines))\b"
    r"|[？?])",
    re.IGNORECASE,
)

MECHANICAL_TRANSITION_RE = re.compile(
    r"^\s*(?:首先|其次|再次|此外|另外|最后|总而言之|综上所述|第一|第二|第三|另一方面"
    r"|First(?:ly)?|Second(?:ly)?|Third(?:ly)?|Furthermore|Moreover|In\s+addition|Finally|In\s+conclusion)\b[，,:：\s]*",
    re.IGNORECASE,
)

NATURAL_BRIDGE_RE = re.compile(
    r"(?:但|不过|然而|相反|换句话说|正因如此|因此|所以|结果|相比之下|回到|再看|进一步|问题在于|代价是|更麻烦的是"
    r"|\b(?:but|however|yet|still|instead|because|so|therefore|as\s+a\s+result|meanwhile|in\s+contrast|that\s+said)\b)",
    re.IGNORECASE,
)

ENDING_CLICHE_RE = re.compile(
    r"(?:综上所述|总而言之|展望未来|未来可期|让我们(?:一起|共同|拭目以待)|相信在不久的将来"
    r"|携手共进|谱写新篇章|任重道远|值得我们深思"
    r"|\b(?:in\s+conclusion|to\s+sum\s+up|as\s+we\s+look\s+to\s+the\s+future|only\s+time\s+will\s+tell|the\s+future\s+is\s+bright)\b)",
    re.IGNORECASE,
)

ACTION_OR_CLOSURE_RE = re.compile(
    r"(?:下一步|行动项|建议|止损|记住|回到开头|底线是|代价|决定|选择|复盘|验收|清单"
    r"|\b(?:next\s+step|action\s+item|takeaway|bottom\s+line|rule\s+of\s+thumb|checklist|trade-?off)\b)",
    re.IGNORECASE,
)

ZH_STOPWORDS = {
    "我们", "你们", "他们", "这个", "那个", "一个", "一种", "一些", "已经", "正在",
    "可以", "需要", "应该", "如果", "因为", "所以", "但是", "而且", "或者", "以及",
    "进行", "通过", "关于", "对于", "其实", "就是", "不是", "没有", "自己", "什么",
    "这样", "那样", "这里", "那里", "还是", "非常", "比较", "目前", "现在", "时候",
}

EN_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "have", "has", "had",
    "are", "was", "were", "been", "being", "will", "would", "could", "should",
    "into", "about", "over", "under", "than", "then", "them", "they", "their",
    "there", "here", "when", "where", "which", "while", "what", "who", "how",
    "not", "but", "can", "all", "any", "our", "your", "its", "more", "most",
    "some", "such", "very", "just", "also", "only", "even", "much", "many",
}


def _para_line_span(p: ParagraphItem) -> tuple[int, int]:
    if not p.sentences:
        return p.line_no, p.line_no
    start = min(p.line_no, *(s.line_no for s in p.sentences))
    end = max(p.line_no, *(s.line_no for s in p.sentences))
    return start, end


def _extract_content_terms(text: str) -> set[str]:
    """Extract normalized content keywords (CJK 2-grams + English words >= 3 chars)."""
    terms: set[str] = set()
    # English / alphanumeric words
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text):
        wl = w.lower()
        if wl not in EN_STOPWORDS:
            terms.add(wl)
    # CJK contiguous chunks -> 2-char bigrams for lightweight zero-dep semantic overlap
    for chunk in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        if len(chunk) == 2:
            if chunk not in ZH_STOPWORDS:
                terms.add(chunk)
        else:
            for i in range(len(chunk) - 1):
                bg = chunk[i : i + 2]
                if bg not in ZH_STOPWORDS:
                    terms.add(bg)
    return terms


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / len(a | b)


def _snippet(text: str, limit: int = 48) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    return clean if len(clean) <= limit else clean[:limit] + "…"


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return round(max(lo, min(hi, val)), 1)


def analyze_discourse(
    text: str,
    lang: str = "auto",
    preset: str = "general",
) -> dict[str, Any]:
    """Run 4-dimension discourse-level diagnostics with paragraph line anchors,
    rationale, actionable suggestions, and strengths to preserve."""
    detected_lang = detect_language(text, lang)
    paragraphs, _, _ = extract_prose_structure(text)

    if not paragraphs:
        return {
            "score_direction": "higher_is_better",
            "language": detected_lang,
            "preset": preset,
            "paragraph_count": 0,
            "overall_score": 0.0,
            "verdict": "INSUFFICIENT_TEXT",
            "dimensions": {
                "opening_clarity": 0.0,
                "transition_flow": 0.0,
                "density_rhythm": 0.0,
                "ending_echo": 0.0,
            },
            "paragraph_profile": [],
            "findings": [],
            "strengths": [],
        }

    findings: list[dict[str, Any]] = []
    strengths: list[dict[str, Any]] = []

    # Build per-paragraph profile
    para_terms: list[set[str]] = []
    para_profile: list[dict[str, Any]] = []
    densities: list[float] = []

    for idx, p in enumerate(paragraphs):
        l_start, l_end = _para_line_span(p)
        facts = extract_fact_tokens(p.text)
        fact_count = sum(len(v) for v in facts.values()) if isinstance(facts, dict) else len(facts)
        # Concrete anchors: numbers/facts + quoted phrases + inline code/proper nouns
        quotes = len(re.findall(r"[「『“\"][^」』”\"\n]{2,24}[」』”\"]", p.text))
        density = round(((fact_count * 1.5 + quotes * 0.8) / max(p.tokens, 12)) * 100.0, 2)
        densities.append(density)
        terms = _extract_content_terms(p.text)
        para_terms.append(terms)

        role = "body"
        if idx == 0:
            role = "opening"
        elif idx == len(paragraphs) - 1 and len(paragraphs) > 1:
            role = "ending"

        para_profile.append(
            {
                "paragraph_index": idx + 1,
                "line_start": l_start,
                "line_end": l_end,
                "tokens": p.tokens,
                "sentence_count": len(p.sentences),
                "fact_count": fact_count,
                "density": density,
                "is_bullet": p.is_bullet,
                "role": role,
                "preview": _snippet(p.text, 42),
            }
        )

    # =========================================================================
    # Dimension 1: opening_clarity (开篇钩子与核心论点清晰度)
    # =========================================================================
    opening_score = 82.0
    p0 = paragraphs[0]
    p0_start, p0_end = _para_line_span(p0)
    opening_cliche = OPENING_CLICHE_RE.search(p0.text)
    has_thesis_signal = bool(THESIS_SIGNAL_RE.search(p0.text)) or (
        len(paragraphs) > 1 and bool(THESIS_SIGNAL_RE.search(paragraphs[1].text))
    )
    p0_facts = para_profile[0]["fact_count"]

    if opening_cliche:
        opening_score -= 32.0
        findings.append(
            {
                "dimension": "opening_clarity",
                "severity": "high",
                "paragraph_index": 1,
                "line_start": p0_start,
                "line_end": p0_end,
                "issue": "开篇使用宏观背景套话，延迟进入核心论点",
                "evidence": f"命中套话「{opening_cliche.group(0)}」：{_snippet(p0.text)}",
                "rationale": "读者在前 2~3 秒决定是否继续阅读；泛化的时代背景铺垫会稀释问题张力，让人立刻感知到模板化起手。",
                "suggestion": "直接删掉宏观铺垫句，把具体矛盾、真实数据或本文最核心的判断提到第 1 句。",
            }
        )

    if p0.tokens > 180 and not has_thesis_signal:
        opening_score -= 18.0
        findings.append(
            {
                "dimension": "opening_clarity",
                "severity": "mid",
                "paragraph_index": 1,
                "line_start": p0_start,
                "line_end": p0_end,
                "issue": "首段篇幅偏长且缺乏明确主张锚点",
                "evidence": f"首段共 {p0.tokens} tokens，未检测到明确的结论/问题信号。",
                "rationale": "长首段叠加模糊立场会让读者找不到全文主线，增加理解门槛。",
                "suggestion": "将首段控制在 80~140 字内，并用一句直白判断点明“本文要解决什么问题或给出什么结论”。",
            }
        )
    elif p0_facts == 0 and not has_thesis_signal and p0.tokens >= 30:
        opening_score -= 14.0
        findings.append(
            {
                "dimension": "opening_clarity",
                "severity": "low",
                "paragraph_index": 1,
                "line_start": p0_start,
                "line_end": p0_end,
                "issue": "开篇钩子偏抽象，缺少具体场景或事实锚点",
                "evidence": f"首段事实/数据锚点为 0：{_snippet(p0.text)}",
                "rationale": "缺少具体对象、数字或反直觉问题的开篇容易显得空泛，难以抓住注意力。",
                "suggestion": "补充一个具体事件、关键数字或读者切身痛点作为切入口。",
            }
        )

    if not opening_cliche and (p0_facts >= 1 or has_thesis_signal) and p0.tokens <= 180:
        opening_score += 10.0
        strengths.append(
            {
                "dimension": "opening_clarity",
                "paragraph_index": 1,
                "line_start": p0_start,
                "line_end": p0_end,
                "highlight": "开篇直接切入主题，有明确事实或论点钩子",
                "evidence": f"首段 {p0.tokens} tokens，含 {p0_facts} 个事实锚点且无宏观套话。",
                "keep_advice": "保留首段的切入节奏与具体事实锚点，润色时避免补回“随着……发展”之类的背景铺垫。",
            }
        )

    # =========================================================================
    # Dimension 2: transition_flow (段落间递进与转折逻辑)
    # =========================================================================
    transition_score = 84.0
    mech_indices: list[int] = []
    abrupt_jumps: list[tuple[int, int, int]] = []
    natural_bridges = 0

    if len(paragraphs) == 1:
        transition_score = 72.0
        findings.append(
            {
                "dimension": "transition_flow",
                "severity": "low",
                "paragraph_index": 1,
                "line_start": p0_start,
                "line_end": p0_end,
                "issue": "全文仅 1 个段落，无法形成段落递进层次",
                "evidence": f"当前共 1 段（{p0.tokens} tokens）。",
                "rationale": "单段堆砌会压缩视觉呼吸感，也掩盖了“背景→冲突→结论”的逻辑台阶。",
                "suggestion": "按论点或时间线拆分为 3 个以上段落，让每段只承担一个推进动作。",
            }
        )
    else:
        for idx, p in enumerate(paragraphs):
            if MECHANICAL_TRANSITION_RE.search(p.text):
                mech_indices.append(idx)
            if idx > 0:
                if NATURAL_BRIDGE_RE.search(p.text[:60]):
                    natural_bridges += 1
                overlap = _jaccard(para_terms[idx - 1], para_terms[idx])
                has_bridge = bool(NATURAL_BRIDGE_RE.search(p.text[:60])) or bool(
                    MECHANICAL_TRANSITION_RE.search(p.text)
                )
                if overlap == 0.0 and not has_bridge and p.tokens >= 25 and paragraphs[idx - 1].tokens >= 25:
                    l_s, l_e = _para_line_span(p)
                    abrupt_jumps.append((idx + 1, l_s, l_e))

        if len(mech_indices) >= 3 or (len(paragraphs) >= 3 and len(mech_indices) / len(paragraphs) >= 0.5):
            transition_score -= min(36.0, 12.0 * len(mech_indices))
            first_m = mech_indices[0]
            m_start, m_end = _para_line_span(paragraphs[first_m])
            para_nums = "、".join(f"第{i + 1}段" for i in mech_indices[:5])
            findings.append(
                {
                    "dimension": "transition_flow",
                    "severity": "high",
                    "paragraph_index": first_m + 1,
                    "line_start": m_start,
                    "line_end": m_end,
                    "issue": "段落过渡高度机械化（连续使用序号/模板衔接词）",
                    "evidence": f"共 {len(mech_indices)} 段以模板过渡词起手（{para_nums}）。",
                    "rationale": "“首先/其次/此外/最后”式平铺排比是典型机器大纲腔，掩盖了观点之间真正的因果或转折关系。",
                    "suggestion": "删掉机械序号词，改用前一段遗留的问题、代价或反差自然引出下一段。",
                }
            )

        if abrupt_jumps:
            transition_score -= min(28.0, 12.0 * len(abrupt_jumps))
            for p_num, l_s, l_e in abrupt_jumps[:3]:
                findings.append(
                    {
                        "dimension": "transition_flow",
                        "severity": "mid",
                        "paragraph_index": p_num,
                        "line_start": l_s,
                        "line_end": l_e,
                        "issue": f"第 {p_num - 1} 段到第 {p_num} 段存在话题跳跃，缺少承接",
                        "evidence": f"第 {p_num} 段与上段关键词重叠为 0 且段首无转折/因果承接词：{_snippet(paragraphs[p_num - 1].text)}",
                        "rationale": "相邻段落语义突然切换会让读者断片，需要回读才能猜出两段关系。",
                        "suggestion": f"在第 {p_num} 段首句点出与上段的因果、对比或递进关系（不必用“其次/此外”）。",
                    }
                )

        if not abrupt_jumps and len(mech_indices) <= 1 and (natural_bridges >= 1 or len(paragraphs) >= 3):
            transition_score += 8.0
            bridge_idx = min(1, len(paragraphs) - 1)
            b_start, b_end = _para_line_span(paragraphs[bridge_idx])
            strengths.append(
                {
                    "dimension": "transition_flow",
                    "paragraph_index": bridge_idx + 1,
                    "line_start": b_start,
                    "line_end": b_end,
                    "highlight": "段落衔接自然，未依赖机械序号强行串联",
                    "evidence": f"共 {len(paragraphs)} 段，机械过渡 {len(mech_indices)} 处，自然转折/递进 {natural_bridges} 处，无明显语义断层。",
                    "keep_advice": "保持当前段落推进顺序与自然承接方式，避免改写时重新套回“首先/其次/最后”模板。",
                }
            )

    # =========================================================================
    # Dimension 3: density_rhythm (信息密度起伏)
    # =========================================================================
    density_score = 82.0
    mean_density = statistics.mean(densities) if densities else 0.0
    std_density = statistics.pstdev(densities) if len(densities) > 1 else 0.0
    overloaded_paras = [item for item in para_profile if item["tokens"] > 260]
    empty_paras = [item for item in para_profile if item["tokens"] >= 35 and item["fact_count"] == 0 and item["density"] < 0.8]

    if overloaded_paras:
        density_score -= min(24.0, 12.0 * len(overloaded_paras))
        top_ov = overloaded_paras[0]
        findings.append(
            {
                "dimension": "density_rhythm",
                "severity": "mid",
                "paragraph_index": top_ov["paragraph_index"],
                "line_start": top_ov["line_start"],
                "line_end": top_ov["line_end"],
                "issue": f"第 {top_ov['paragraph_index']} 段篇幅过载，阅读压力过高",
                "evidence": f"该段长达 {top_ov['tokens']} tokens（共 {top_ov['sentence_count']} 句）。",
                "rationale": "超长段落会造成大块文字墙，削弱重点句的停留感。",
                "suggestion": "按“观点句 + 论据例证”拆成 2 个自然段，让关键判断独立成段呼吸。",
            }
        )

    if len(paragraphs) >= 3 and mean_density < 1.2 and len(empty_paras) >= 2:
        density_score -= 26.0
        first_empty = empty_paras[0]
        findings.append(
            {
                "dimension": "density_rhythm",
                "severity": "high",
                "paragraph_index": first_empty["paragraph_index"],
                "line_start": first_empty["line_start"],
                "line_end": first_empty["line_end"],
                "issue": "全篇信息密度偏低且缺乏起伏（空泛论述偏多）",
                "evidence": f"平均信息密度 {mean_density:.2f}，共 {len(empty_paras)} 个中长段无具体数据/事实锚点。",
                "rationale": "连续多段停留在抽象道理层面会让读者感觉“说了半天没干货”，也缺少轻重缓急的节奏变化。",
                "suggestion": f"优先在第 {first_empty['paragraph_index']} 段补入具体案例、耗时、对比数字或真实细节，制造信息高峰。",
            }
        )
    elif len(paragraphs) >= 4 and std_density < 0.35 and mean_density < 2.0:
        density_score -= 14.0
        findings.append(
            {
                "dimension": "density_rhythm",
                "severity": "low",
                "paragraph_index": 2,
                "line_start": para_profile[1]["line_start"],
                "line_end": para_profile[1]["line_end"],
                "issue": "各段信息密度过于均匀，缺少张弛起伏",
                "evidence": f"段落密度均值 {mean_density:.2f}，标准差仅 {std_density:.2f}。",
                "rationale": "好文章通常“实证段密、过渡/判断段疏”；全篇密度一条直线容易读累。",
                "suggestion": "把核心论据集中到 1~2 个高密度段落，相邻段落改为短句收束或提出反问。",
            }
        )

    if len(paragraphs) >= 3 and not overloaded_paras and (std_density >= 0.8 or mean_density >= 2.5):
        peak = max(para_profile, key=lambda x: x["density"])
        density_score += 10.0
        strengths.append(
            {
                "dimension": "density_rhythm",
                "paragraph_index": peak["paragraph_index"],
                "line_start": peak["line_start"],
                "line_end": peak["line_end"],
                "highlight": "信息密度有明显高峰与节奏起伏，详略得当",
                "evidence": f"第 {peak['paragraph_index']} 段信息密度峰值 {peak['density']}（含 {peak['fact_count']} 个事实锚点），全篇标准差 {std_density:.2f}。",
                "keep_advice": f"保留第 {peak['paragraph_index']} 段的硬核细节与事实密度，不要把它稀释成泛泛总结。",
            }
        )

    # =========================================================================
    # Dimension 4: ending_echo (结尾收束与上下文呼应)
    # =========================================================================
    ending_score = 80.0
    p_last = paragraphs[-1]
    pl_start, pl_end = _para_line_span(p_last)
    last_idx = len(paragraphs)

    ending_cliche = ENDING_CLICHE_RE.search(p_last.text)
    if ending_cliche:
        ending_score -= 30.0
        findings.append(
            {
                "dimension": "ending_echo",
                "severity": "high",
                "paragraph_index": last_idx,
                "line_start": pl_start,
                "line_end": pl_end,
                "issue": "结尾落入套话总结或空洞口号式升华",
                "evidence": f"末段命中套话「{ending_cliche.group(0)}」：{_snippet(p_last.text)}",
                "rationale": "用“综上所述/未来可期”收尾会瞬间泄气，把前文积累的真实质感打回模板作文。",
                "suggestion": "删掉套话总结句，改为一个具体的行动边界、尚未解决的现实权衡，或直接回扣开篇提出的核心问题。",
            }
        )

    if len(paragraphs) >= 2:
        # Check thematic echo between opening (first 1-2 paras) and ending (last para)
        open_terms = set(para_terms[0])
        if len(paragraphs) >= 4:
            open_terms |= para_terms[1]
        end_terms = para_terms[-1]
        echo_overlap = _jaccard(open_terms, end_terms)
        shared_terms = sorted(open_terms & end_terms)
        has_closure = bool(ACTION_OR_CLOSURE_RE.search(p_last.text))

        if echo_overlap == 0.0 and not has_closure and p_last.tokens >= 20:
            ending_score -= 18.0
            findings.append(
                {
                    "dimension": "ending_echo",
                    "severity": "mid",
                    "paragraph_index": last_idx,
                    "line_start": pl_start,
                    "line_end": pl_end,
                    "issue": "结尾与开篇主线缺少呼应，收束感偏弱",
                    "evidence": f"末段与开篇主题词重叠为 0，且无明确收束/行动锚点：{_snippet(p_last.text)}",
                    "rationale": "前文抛出的问题在结尾没有回响，会让读者觉得文章半途戛然而止或跑题。",
                    "suggestion": "在末段用一句克制的话回扣第 1 段提到的核心对象或矛盾，给读者一个明确的落点。",
                }
            )
        elif not ending_cliche and (len(shared_terms) >= 2 or has_closure):
            ending_score += 12.0
            echo_desc = f"与开篇共享关键词（{'、'.join(shared_terms[:4])}）" if shared_terms else "具备明确收束落点"
            strengths.append(
                {
                    "dimension": "ending_echo",
                    "paragraph_index": last_idx,
                    "line_start": pl_start,
                    "line_end": pl_end,
                    "highlight": "结尾收束克制且与前文形成呼应",
                    "evidence": f"末段无套话升华，{echo_desc}。",
                    "keep_advice": "保留末段的收束落点与回扣关系，切忌为了显得“完整”额外追加鸡汤展望段。",
                }
            )

    dims = {
        "opening_clarity": _clamp(opening_score),
        "transition_flow": _clamp(transition_score),
        "density_rhythm": _clamp(density_score),
        "ending_echo": _clamp(ending_score),
    }
    overall = round(
        dims["opening_clarity"] * 0.25
        + dims["transition_flow"] * 0.25
        + dims["density_rhythm"] * 0.25
        + dims["ending_echo"] * 0.25,
        1,
    )

    if overall >= 80.0 and not any(f["severity"] == "high" for f in findings):
        verdict = "STRONG_STRUCTURE"
    elif overall >= 60.0:
        verdict = "NEEDS_POLISH"
    else:
        verdict = "WEAK_STRUCTURE"

    # Sort findings by severity then paragraph order
    sev_rank = {"high": 0, "mid": 1, "low": 2}
    findings.sort(key=lambda x: (sev_rank.get(x["severity"], 3), x["paragraph_index"]))

    return {
        "score_direction": "higher_is_better",
        "language": detected_lang,
        "preset": preset,
        "paragraph_count": len(paragraphs),
        "overall_score": overall,
        "verdict": verdict,
        "dimensions": dims,
        "density_stats": {
            "mean": round(mean_density, 2),
            "std": round(std_density, 2),
        },
        "paragraph_profile": para_profile,
        "findings": findings,
        "strengths": strengths,
    }


def render_discourse_markdown(discourse: dict[str, Any]) -> str:
    """Render discourse diagnostics as Markdown section."""
    dims = discourse.get("dimensions") or {}
    lines: list[str] = [
        "## 篇章结构诊断（4 维健康度，满分 100）",
        f"- **篇章综合结论**：`{discourse.get('verdict', 'N/A')}`（综合分 `{discourse.get('overall_score', 0.0)} / 100`，共 `{discourse.get('paragraph_count', 0)}` 段）",
        f"- 开篇钩子与论点清晰度 (`opening_clarity`)：`{dims.get('opening_clarity', 0.0)}`",
        f"- 段落递进与转折逻辑 (`transition_flow`)：`{dims.get('transition_flow', 0.0)}`",
        f"- 信息密度起伏 (`density_rhythm`)：`{dims.get('density_rhythm', 0.0)}`",
        f"- 结尾收束与上下文呼应 (`ending_echo`)：`{dims.get('ending_echo', 0.0)}`",
    ]

    findings = discourse.get("findings") or []
    if findings:
        lines.append("")
        lines.append(f"### 篇章结构问题与修改依据（共 {len(findings)} 处）")
        for f in findings:
            loc = f"第{f['paragraph_index']}段 L{f['line_start']}-L{f['line_end']}"
            lines.append(f"- **[{f['severity'].upper()}][{loc}][{f['dimension']}]** {f['issue']}")
            lines.append(f"  - 证据：{f['evidence']}")
            lines.append(f"  - 修改依据：{f['rationale']}")
            lines.append(f"  - 建议：{f['suggestion']}")

    strengths = discourse.get("strengths") or []
    if strengths:
        lines.append("")
        lines.append(f"### 篇章优点与保留建议（共 {len(strengths)} 处）")
        for s in strengths:
            loc = f"第{s['paragraph_index']}段 L{s['line_start']}-L{s['line_end']}"
            lines.append(f"- **[KEEP][{loc}][{s['dimension']}]** {s['highlight']}")
            lines.append(f"  - 依据：{s['evidence']}")
            lines.append(f"  - 保留建议：{s['keep_advice']}")

    return "\n".join(lines)


def format_discourse_cli_summary(discourse: dict[str, Any]) -> str:
    """Compact plain-text summary for CLI output."""
    dims = discourse.get("dimensions") or {}
    lines = [
        "",
        f"=== Discourse Structure Audit ({discourse.get('verdict')}, {discourse.get('overall_score')}/100, {discourse.get('paragraph_count')} paras) ===",
        (
            f"  Opening={dims.get('opening_clarity', 0.0)} | "
            f"Transition={dims.get('transition_flow', 0.0)} | "
            f"Density={dims.get('density_rhythm', 0.0)} | "
            f"Ending={dims.get('ending_echo', 0.0)}"
        ),
    ]
    for f in (discourse.get("findings") or [])[:5]:
        lines.append(
            f"  [!] P{f['paragraph_index']} (L{f['line_start']}-L{f['line_end']}) "
            f"{f['issue']} -> {f['suggestion']}"
        )
    for s in (discourse.get("strengths") or [])[:3]:
        lines.append(
            f"  [+] P{s['paragraph_index']} (L{s['line_start']}-L{s['line_end']}) "
            f"{s['highlight']} -> {s['keep_advice']}"
        )
    return "\n".join(lines)
