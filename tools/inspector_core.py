#!/usr/bin/env python3
"""
inspector_core.py — Shared annotation, surgical Fix-Prompt builder, Fact/Term-Lock
comparison, Voice DNA wrapper, and safe benchmark loader.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "human-voice" / "scripts"
BENCH_DIR = REPO_ROOT / "benchmarks"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from audit import (  # noqa: E402
    EN_GREASY_MARKERS,
    PARA_END_CLINCHER_RE,
    PARA_LEAD_TRANSITION_RE,
    PERSONA_COSPLAY_RE,
    ZH_GREASY_MARKERS,
    _parse_lock_terms,
    _suggest_fix,
    analyze_text,
    compare_reports,
)
from text_utils import extract_prose_structure  # noqa: E402
from voice_extract import extract_voice_profile, render_profile_markdown  # noqa: E402


PRESET_GUIDANCE: dict[str, str] = {
    "general": "保持自然平实的人类书面语，语域前后一致，避免套话与油腻口语。",
    "tech": "一线工程师对同行说话的克制语体：结论前置、保留具体版本/耗时/报错，不科普基础概念。",
    "essay": "克制、有明确判断与思考呼吸感的非虚构长文：拆掉段首承上启下与段末警句感叹，禁止播客口语与专栏腔。",
    "workplace": "结论与行动项前置、责任清晰、清零互联网黑话（赋能/抓手/闭环/对齐），尊重读者时间。",
    "academic": "保持客观严谨的学术语体：严禁口语化或感叹号，保留全部学科术语与实验边界，仅清理模板过渡与浮夸词。",
    "social": "真实克制的个人体验分享：允许具体使用痛点与小毛边，严禁营销号词汇、感叹号轰炸与 Emoji 堆砌。",
}

BENCHMARK_CATALOG: list[dict[str, Any]] = [
    {
        "id": "zh_stealth_ai",
        "title": "《罐车运输食用油》法律现实主义（Gen-2 隐蔽专栏 AI 校准）",
        "preset": "essay",
        "lock_terms": "法律现实主义,法条主义,GB/T 30354-2013,GB 44917-2024,第四十一条,第一百三十二条",
        "before_file": "zh_stealth_ai_before.md",
        "after_file": "zh_stealth_ai_after.md",
    },
    {
        "id": "zh_tech_blog",
        "title": "中文技术复盘：慢查询事故排查",
        "preset": "tech",
        "lock_terms": "",
        "before_file": "zh_tech_blog_before.md",
        "after_file": "zh_tech_blog_after.md",
    },
    {
        "id": "zh_essay",
        "title": "中文深度观点：AI 时代个人写作的价值",
        "preset": "essay",
        "lock_terms": "",
        "before_file": "zh_essay_before.md",
        "after_file": "zh_essay_after.md",
    },
    {
        "id": "zh_workplace",
        "title": "中文职场复盘：Q3 结算模块延期",
        "preset": "workplace",
        "lock_terms": "",
        "before_file": "zh_workplace_before.md",
        "after_file": "zh_workplace_after.md",
    },
    {
        "id": "en_tech",
        "title": "English Tech Post: Kafka Monolith Split Lesson",
        "preset": "tech",
        "lock_terms": "",
        "before_file": "en_tech_before.md",
        "after_file": "en_tech_after.md",
    },
    {
        "id": "zh_academic",
        "title": "中文学术论文：焊缝缺陷检测（含 Term-Lock）",
        "preset": "academic",
        "lock_terms": "注意力机制,消融实验,F1分数,基线模型",
        "before_file": "zh_academic_before.md",
        "after_file": "zh_academic_after.md",
    },
    {
        "id": "zh_social",
        "title": "中文社媒体验：降噪耳机测评（去豆包油腻体）",
        "preset": "social",
        "lock_terms": "",
        "before_file": "zh_social_before.md",
        "after_file": "zh_social_after.md",
    },
    {
        "id": "zh_deepseek_essay",
        "title": "DeepSeek 公众号体：企业 Agent 落地账本（自训练校准）",
        "preset": "essay",
        "lock_terms": "Agent,RAG,Token,SLA",
        "before_file": "zh_deepseek_essay_before.md",
        "after_file": "zh_deepseek_essay_after.md",
    },
    {
        "id": "en_stealth_tech",
        "title": "GPT/Claude Em-Dash Tech Postmortem: MCP Windows Hang",
        "preset": "tech",
        "lock_terms": "MCP,stdio,JSON-RPC,p99",
        "before_file": "en_stealth_tech_before.md",
        "after_file": "en_stealth_tech_after.md",
    },
    {
        "id": "en_academic",
        "title": "WP:AISIGNS Academic Prose: ResNet-50 Defect Ablation",
        "preset": "academic",
        "lock_terms": "ResNet-50,ablation,F1-score,baseline",
        "before_file": "en_academic_before.md",
        "after_file": "en_academic_after.md",
    },
    {
        "id": "human_control_zh",
        "title": "纯人类阴性对照：中文旧书店随笔",
        "preset": "essay",
        "lock_terms": "",
        "before_file": "human_control_zh.md",
        "after_file": "",
    },
    {
        "id": "human_control_en",
        "title": "纯人类阴性对照：English Plain-Text Work Log",
        "preset": "essay",
        "lock_terms": "",
        "before_file": "human_control_en.md",
        "after_file": "",
    },
]
_BENCHMARK_MAP = {item["id"]: item for item in BENCHMARK_CATALOG}


def normalize_lock_terms(raw_terms: str | list[str] | None) -> list[str]:
    if not raw_terms:
        return []
    if isinstance(raw_terms, list):
        return [str(t).strip() for t in raw_terms if str(t).strip()]
    return _parse_lock_terms(raw_terms)


def _sentence_extra_issues(sent_text: str, preset: str) -> list[str]:
    extra: list[str] = []
    for p_hit in PERSONA_COSPLAY_RE.findall(sent_text):
        extra.append(f"贴标人设打卡「{p_hit}」")
    for w, _ in ZH_GREASY_MARKERS:
        if w in sent_text:
            extra.append(f"油腻/营销号词「{w}」")
    for pat, _ in EN_GREASY_MARKERS:
        m = re.search(pat, sent_text, re.I)
        if m:
            extra.append(f"Over-casual '{m.group(0)}'")
    if preset == "academic" and ("!" in sent_text or "！" in sent_text):
        extra.append("学术文本出现感叹号")
    return extra


def _classify_severity(issues: list[str]) -> str:
    if not issues:
        return "none"
    high_keywords = (
        "套话词",
        "模板句式",
        "cliché",
        "通稿式",
        "专栏警句",
        "元叙事",
        "油腻",
        "Over-casual",
        "感叹号",
        "设问自答",
        "语域割裂",
    )
    if len(issues) >= 2 or any(k in item for item in issues for k in high_keywords):
        return "high"
    return "mid"


def build_fix_prompt(
    report: dict[str, Any],
    raw_text: str,
    preset: str = "general",
    lock_terms: list[str] | None = None,
    annotated_sentences: list[dict[str, Any]] | None = None,
) -> str:
    """Build a surgical, copy-ready rewrite prompt from real diagnostic findings."""
    terms = lock_terms or []
    preset_rule = PRESET_GUIDANCE.get(preset, PRESET_GUIDANCE["general"])

    lines: list[str] = [
        f"请帮我按【{preset}】文体对下面这篇文稿做外科手术式重写（目标：消除机器味与第2代专栏伪人味，同时禁止改写得油腻或丢失事实）。",
        "",
        "### 一、风格与边界铁律",
        f"1. **语域目标**：{preset_rule}",
        "2. **最小干预**：没有病灶的自然句子尽量保留原样，不要为了改而改。",
        "3. **焦点剪裁**：背景通报与法条/规范细节只留服务于核心论点的要点，严禁“对A…对B…对C…”全量平铺罗列。",
        "4. **Fact-Lock 事实锁**：原文所有真实数字、百分比、日期、版本号、代码符号与谨慎程度词（可能/目前/尚未）必须 100% 保留，严禁编造新数据或新事例。",
    ]
    if terms:
        lines.append(f"5. **Term-Lock 术语锁（必须原样保留，一字不改）**：{'、'.join(terms)}")

    if report.get("structure_flags"):
        lines.append("")
        lines.append("### 二、本次体检发现的篇章结构病灶（请优先打散）")
        for fl in report["structure_flags"]:
            lines.append(f"- {fl}")

    if report.get("over_humanization_flags"):
        lines.append("")
        lines.append("### 三、过度拟人/油腻告警（必须清理）")
        for fl in report["over_humanization_flags"]:
            lines.append(f"- {fl}")

    # Pick up to 8 highest-severity sentence hotspots
    hotspots: list[dict[str, Any]] = []
    if annotated_sentences:
        hotspots = [s for s in annotated_sentences if s["issues"]]
        hotspots.sort(key=lambda s: (0 if s["severity"] == "high" else 1, -len(s["issues"])))
    if hotspots:
        lines.append("")
        lines.append("### 四、重点病灶句及修改方向")
        for item in hotspots[:8]:
            lines.append(f"- [第{item['line']}行] {item['text']}")
            lines.append(f"  - 问题：{'；'.join(item['issues'])}")
            lines.append(f"  - 改法：{item['suggestion']}")

    lines.extend([
        "",
        "### 待修改原文",
        "```markdown",
        raw_text.strip(),
        "```",
    ])
    return "\n".join(lines)


def inspect_with_annotations(
    text: str,
    preset: str = "general",
    lang: str = "auto",
    lock_terms: str | list[str] | None = None,
) -> dict[str, Any]:
    """Run full audit and attach paragraph/sentence-level annotations and surgical fix prompt."""
    terms = normalize_lock_terms(lock_terms)
    report = analyze_text(text, lang=lang, preset=preset, top_n=0, lock_terms=terms)
    raw_sent_issues: dict[int, list[str]] = report.pop("sentence_issues", {})
    # Normalize keys in case JSON roundtrip occurred
    sent_issues_map: dict[int, list[str]] = {int(k): list(v) for k, v in raw_sent_issues.items()}

    paragraphs, _, _ = extract_prose_structure(text)
    annotated_paragraphs: list[dict[str, Any]] = []
    flat_sentences: list[dict[str, Any]] = []
    sent_idx = 0

    for p_idx, p in enumerate(paragraphs):
        para_flags: list[str] = []
        if p.has_bold_lead:
            para_flags.append("加粗小标题列表")
        elif p.is_bullet:
            para_flags.append("列表项")
        if not p.is_bullet and PARA_LEAD_TRANSITION_RE.search(p.text):
            para_flags.append("段首承上启下")
        if not p.is_bullet and p.sentences and PARA_END_CLINCHER_RE.search(p.sentences[-1].text):
            para_flags.append("段末警句定调")

        para_sents: list[dict[str, Any]] = []
        for s in p.sentences:
            issues = list(sent_issues_map.get(sent_idx, []))
            for extra in _sentence_extra_issues(s.text, preset):
                if extra not in issues:
                    issues.append(extra)
            severity = _classify_severity(issues)
            suggestion = _suggest_fix(issues) if issues else ""
            s_obj = {
                "id": sent_idx,
                "line": s.line_no,
                "text": s.text,
                "tokens": s.tokens,
                "severity": severity,
                "issues": issues,
                "suggestion": suggestion,
            }
            para_sents.append(s_obj)
            flat_sentences.append(s_obj)
            sent_idx += 1

        annotated_paragraphs.append(
            {
                "index": p_idx,
                "line": p.line_no,
                "tokens": p.tokens,
                "is_bullet": p.is_bullet,
                "flags": para_flags,
                "sentences": para_sents,
            }
        )

    fix_prompt = build_fix_prompt(
        report,
        text,
        preset=preset,
        lock_terms=terms,
        annotated_sentences=flat_sentences,
    )
    report_md = render_markdown_report(report, flat_sentences)

    return {
        "report": report,
        "paragraphs": annotated_paragraphs,
        "sentences": flat_sentences,
        "fix_prompt": fix_prompt,
        "report_markdown": report_md,
    }


def render_markdown_report(report: dict[str, Any], annotated_sentences: list[dict[str, Any]] | None = None) -> str:
    dims = report["dimensions"]
    rhy = report["rhythm"]
    lines = [
        f"# Human-Voice 文本检验报告（preset: `{report['preset']}` | lang: `{report['language']}`）",
        "",
        f"- **综合结论**：`{report['verdict']}`",
        f"- **AI 风险分**：`{report['ai_risk_score']} / 100`（`<= 25` 为自然合格）",
        f"- **油腻/过度拟人分**：`{report['over_humanization_score']} / 100`（`<= 25` 正常）",
        f"- **篇幅与节奏**：`{report['total_tokens']}` tokens | `{report['sentence_count']}` 句 | 均长 `{rhy['avg_sentence_tokens']}` | 句长 CV `{rhy['cv']}`",
        "",
        "## 五维评分明细",
        f"- 词汇套话 (`lexical_cliche`, 28%)：`{dims['lexical_cliche']}`",
        f"- 句式模板 (`syntax_template`, 22%)：`{dims['syntax_template']}`",
        f"- 节奏均质 (`rhythm_uniformity`, 20%)：`{dims['rhythm_uniformity']}`",
        f"- 结构八股 (`structural_formula`, 16%)：`{dims['structural_formula']}`",
        f"- 空心抽象 (`abstract_vagueness`, 14%)：`{dims['abstract_vagueness']}`",
    ]
    if report.get("structure_flags"):
        lines.append("")
        lines.append("## 结构告警")
        for fl in report["structure_flags"]:
            lines.append(f"- {fl}")
    if report.get("over_humanization_flags"):
        lines.append("")
        lines.append("## 防油腻告警")
        for fl in report["over_humanization_flags"]:
            lines.append(f"- {fl}")

    issues_list = [s for s in (annotated_sentences or []) if s.get("issues")]
    if issues_list:
        lines.append("")
        lines.append(f"## 逐句病灶清单（共 {len(issues_list)} 处）")
        for item in issues_list:
            lines.append(f"- **[L{item['line']}][{item['severity']}]** {'；'.join(item['issues'])}")
            lines.append(f"  - 原句：{item['text']}")
            lines.append(f"  - 建议：{item['suggestion']}")
    return "\n".join(lines)


def compare_with_report(
    before_text: str,
    after_text: str,
    preset: str = "general",
    lang: str = "auto",
    lock_terms: str | list[str] | None = None,
) -> dict[str, Any]:
    terms = normalize_lock_terms(lock_terms)
    b_rep = analyze_text(before_text, lang=lang, preset=preset, top_n=0, lock_terms=terms)
    a_rep = analyze_text(after_text, lang=lang, preset=preset, top_n=0, lock_terms=terms)
    b_rep.pop("sentence_issues", None)
    a_rep.pop("sentence_issues", None)
    return compare_reports(b_rep, a_rep, before_text=before_text, after_text=after_text)


def extract_voice_dna(samples: list[str], name: str = "My Voice") -> dict[str, Any]:
    clean_samples = [s.strip() for s in samples if s and s.strip()]
    if not clean_samples:
        raise ValueError("Provide at least one non-empty writing sample.")
    profile = extract_voice_profile(clean_samples, name=name or "My Voice")
    md = render_profile_markdown(profile)
    return {"profile": profile, "markdown": md}


def list_benchmarks() -> list[dict[str, Any]]:
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "preset": item["preset"],
            "lock_terms": item["lock_terms"],
            "has_after": bool(item["after_file"]),
        }
        for item in BENCHMARK_CATALOG
    ]


def load_benchmark(bench_id: str) -> dict[str, Any]:
    if bench_id not in _BENCHMARK_MAP:
        raise KeyError(f"Unknown benchmark id: {bench_id}")
    meta = _BENCHMARK_MAP[bench_id]
    before_path = (BENCH_DIR / meta["before_file"]).resolve()
    if before_path.parent != BENCH_DIR.resolve() or not before_path.is_file():
        raise FileNotFoundError(f"Benchmark file missing: {meta['before_file']}")
    before_txt = before_path.read_text(encoding="utf-8", errors="replace")

    after_txt = ""
    if meta["after_file"]:
        after_path = (BENCH_DIR / meta["after_file"]).resolve()
        if after_path.parent == BENCH_DIR.resolve() and after_path.is_file():
            after_txt = after_path.read_text(encoding="utf-8", errors="replace")

    return {
        "id": meta["id"],
        "title": meta["title"],
        "preset": meta["preset"],
        "lock_terms": meta["lock_terms"],
        "before": before_txt,
        "after": after_txt,
    }
