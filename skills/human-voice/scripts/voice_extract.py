#!/usr/bin/env python3
"""
voice_extract.py — Personal Voice DNA Extractor v2 (Zero Dependencies).

Extracts measurable writing style traits without broken CJK character slicing:
  - Sentence length distribution (mean, median, std, CV, short/long ratios)
  - Paragraph pacing & punctuation density
  - Discourse marker preferences (transition / causal / hedging habits)
  - Auto-selected real sentence/paragraph exemplars (Few-shot style anchors)
  - Zero-occurrence AI clichés observed in the author's real samples
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import statistics
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audit import EN_HIGH_CLICHES, ZH_HIGH_CLICHES  # noqa: E402
from text_utils import (  # noqa: E402
    SentenceItem,
    detect_language,
    extract_prose_structure,
    mean_std_cv,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


ZH_DISCOURSE_GROUPS: dict[str, list[str]] = {
    "转折习惯": ["不过", "但", "但是", "可是", "然而", "反倒是", "偏偏", "却"],
    "因果衔接": ["所以", "因此", "于是", "结果", "好在", "怪不得"],
    "口语缓冲": ["其实", "老实说", "说到底", "干脆", "顺手", "反正", "毕竟", "大概", "好家伙"],
}

EN_DISCOURSE_GROUPS: dict[str, list[str]] = {
    "contrast": ["but", "however", "though", "yet", "instead", "actually"],
    "causal": ["so", "therefore", "turns out", "because"],
    "conversational": ["honestly", "probably", "frankly", "anyway", "mostly"],
}


def _count_discourse_markers(prose_join: str, lang: str) -> dict[str, dict[str, int]]:
    results: dict[str, dict[str, int]] = {}
    if lang == "zh":
        for group, words in ZH_DISCOURSE_GROUPS.items():
            counts: dict[str, int] = {}
            remaining = prose_join
            # Count longer tokens first to avoid double-counting substrings (e.g. "但是" before "但")
            for w in sorted(words, key=len, reverse=True):
                c = remaining.count(w)
                if c:
                    counts[w] = c
                    remaining = remaining.replace(w, " ")
            if counts:
                results[group] = dict(sorted(counts.items(), key=lambda kv: kv[1], reverse=True))
    else:
        for group, words in EN_DISCOURSE_GROUPS.items():
            counts = {}
            for w in words:
                c = len(re.findall(rf"\b{re.escape(w)}\b", prose_join, re.IGNORECASE))
                if c:
                    counts[w] = c
            if counts:
                results[group] = dict(sorted(counts.items(), key=lambda kv: kv[1], reverse=True))
    return results


def _select_style_exemplars(sentences: list[SentenceItem], lang: str, limit: int = 3) -> list[str]:
    """Pick 2-3 clean, concrete, representative sentences from the author's samples."""
    candidates: list[tuple[float, str]] = []
    cliche_words = [w for w, _ in ZH_HIGH_CLICHES]

    for s in sentences:
        if not (10 <= s.tokens <= 58):
            continue
        if " CODE " in f" {s.text} ":
            continue
        if any(w in s.text for w in cliche_words):
            continue
        if any(re.search(pat, s.text, re.I) for pat, _ in EN_HIGH_CLICHES):
            continue

        score = 0.0
        # Prefer sentences with concrete details, conversational rhythm, or clear punctuation
        if re.search(r"\d", s.text):
            score += 2.0
        if any(ch in s.text for ch in ("？", "?", "—", "（", "(", "：", ":", "“", "\"")):
            score += 1.5
        if re.search(r"(?:我|自己|当时|结果|其实|不过|\bI\b|\bwe\b|\bactually\b|\bbut\b)", s.text, re.I):
            score += 1.5
        if 14 <= s.tokens <= 40:
            score += 1.5
        candidates.append((score, s.text))

    candidates.sort(key=lambda x: x[0], reverse=True)
    picked: list[str] = []
    seen_prefix: set[str] = set()
    for _, txt in candidates:
        prefix = txt[:16]
        if prefix in seen_prefix:
            continue
        seen_prefix.add(prefix)
        picked.append(txt)
        if len(picked) >= limit:
            break
    return picked


def extract_voice_profile(texts: list[str], name: str = "Author Voice") -> dict[str, Any]:
    all_paragraphs: list[Any] = []
    all_sentences: list[SentenceItem] = []
    combined_raw = "\n\n".join(texts)

    for txt in texts:
        paras, sents, _ = extract_prose_structure(txt)
        all_paragraphs.extend(paras)
        all_sentences.extend(sents)

    total_tokens = sum(s.tokens for s in all_sentences)
    lang = detect_language(combined_raw, "auto")
    lengths = [s.tokens for s in all_sentences]
    avg_len, std_len, cv = mean_std_cv(lengths)
    median_len = round(statistics.median(lengths), 1) if lengths else 0.0

    short_ratio = round(sum(1 for x in lengths if x <= 12) / max(len(lengths), 1), 3)
    long_ratio = round(sum(1 for x in lengths if x >= 32) / max(len(lengths), 1), 3)

    para_sent_counts = [len(p.sentences) for p in all_paragraphs if not p.is_bullet]
    avg_sents_per_para = round(sum(para_sent_counts) / max(len(para_sent_counts), 1), 2)
    single_sent_para_ratio = round(
        sum(1 for c in para_sent_counts if c == 1) / max(len(para_sent_counts), 1), 3
    )
    bullet_para_ratio = round(
        sum(1 for p in all_paragraphs if p.is_bullet) / max(len(all_paragraphs), 1), 3
    )

    prose_join = "\n".join(s.text for s in all_sentences)
    per_k = max(total_tokens / 1000.0, 0.1)

    punct_per_1k = {
        "question": round((prose_join.count("?") + prose_join.count("？")) / per_k, 1),
        "exclaim": round((prose_join.count("!") + prose_join.count("！")) / per_k, 1),
        "dash_or_ellipsis": round(
            (prose_join.count("——") + prose_join.count("—") + prose_join.count("…") + prose_join.count("...")) / per_k,
            1,
        ),
        "parens": round((prose_join.count("(") + prose_join.count("（")) / per_k, 1),
        "colon": round((prose_join.count(":") + prose_join.count("：")) / per_k, 1),
    }

    fp_count = len(re.findall(r"(?:我(?:们)?|\bI\b|\bwe\b|\bmy\b|\bour\b)", prose_join, re.I))
    sp_count = len(re.findall(r"(?:你(?:们)?|\byou\b|\byour\b)", prose_join, re.I))

    discourse_markers = _count_discourse_markers(prose_join, lang)
    exemplars = _select_style_exemplars(all_sentences, lang, limit=3)

    avoided: list[str] = []
    if lang == "zh":
        for w, _ in ZH_HIGH_CLICHES[:12]:
            if w not in prose_join:
                avoided.append(w)
    else:
        for pat, _ in EN_HIGH_CLICHES[:12]:
            if not re.search(pat, prose_join, re.I):
                clean_w = pat.replace(r"\b", "").replace(r"\w*", "").replace(r"(?:\s+shift)?", "")
                avoided.append(clean_w)

    low_target = max(6, int(round(avg_len * 0.65)))
    high_target = max(low_target + 10, int(round(avg_len * 1.45)))

    return {
        "name": name,
        "language": lang,
        "sample_count": len(texts),
        "total_tokens": total_tokens,
        "sentence_count": len(all_sentences),
        "paragraph_count": len(all_paragraphs),
        "sentence_rhythm": {
            "mean_tokens": round(avg_len, 1),
            "median_tokens": median_len,
            "std_tokens": round(std_len, 1),
            "cv": round(cv, 3),
            "short_ratio_le_12": short_ratio,
            "long_ratio_ge_32": long_ratio,
            "target_range": f"{low_target}~{high_target} tokens (keep CV >= {max(0.38, round(cv * 0.9, 2))})",
        },
        "paragraph_rhythm": {
            "avg_sentences_per_para": avg_sents_per_para,
            "single_sentence_para_ratio": single_sent_para_ratio,
            "bullet_para_ratio": bullet_para_ratio,
        },
        "punctuation_per_1k_tokens": punct_per_1k,
        "perspective_per_1k_tokens": {
            "first_person": round(fp_count / per_k, 1),
            "second_person": round(sp_count / per_k, 1),
        },
        "discourse_markers": discourse_markers,
        "style_exemplars": exemplars,
        "never_used_ai_cliches": avoided[:8],
    }


def render_profile_markdown(profile: dict[str, Any]) -> str:
    sr = profile["sentence_rhythm"]
    pr = profile["paragraph_rhythm"]
    pp = profile["punctuation_per_1k_tokens"]
    pv = profile["perspective_per_1k_tokens"]

    lines = [
        f"# Voice Profile: {profile['name']}",
        "",
        f"> Extracted from {profile['sample_count']} sample(s) | {profile['total_tokens']} tokens | {profile['sentence_count']} sentences | Primary language: `{profile['language']}`",
        "",
        "## 1. 量化指纹（Quantitative DNA）",
        f"- **句长分布**：均值 `{sr['mean_tokens']}` / 中位数 `{sr['median_tokens']}` / 变异系数 `CV = {sr['cv']}`",
        f"- **短长句比例**：短句 (<=12 tokens) `{int(sr['short_ratio_le_12'] * 100)}%` | 长句 (>=32 tokens) `{int(sr['long_ratio_ge_32'] * 100)}%`",
        f"- **段落节奏**：平均每段 `{pr['avg_sentences_per_para']}` 句 | 单句成段占比 `{int(pr['single_sentence_para_ratio'] * 100)}%` | 列表占比 `{int(pr['bullet_para_ratio'] * 100)}%`",
        f"- **标点密度（每千 token）**：问号 `{pp['question']}` | 感叹号 `{pp['exclaim']}` | 破折号/省略号 `{pp['dash_or_ellipsis']}` | 括号 `{pp['parens']}` | 冒号 `{pp['colon']}`",
        f"- **人称视角（每千 token）**：第一人称 `{pv['first_person']}` | 第二人称 `{pv['second_person']}`",
        "",
        "## 2. 话语标记与改写硬约束（Prompt Constraints）",
        f"1. **节奏锚点**：控制句长波动范围在 `{sr['target_range']}`，交替使用短句下判断与长句讲因果。",
        f"2. **段落结构**：每段尽量控制在 `{max(1, round(pr['avg_sentences_per_para']))}` 句左右；{'允许适当单句成段制造停顿。' if pr['single_sentence_para_ratio'] >= 0.2 else '以连贯多句段落为主，少用孤立单句。'}",
        f"3. **列表克制**：原样本列表占比仅 `{int(pr['bullet_para_ratio'] * 100)}%`，避免把连续论证拆成加粗小标题列表。",
        f"4. **标点克制**：{'极少用感叹号，保持克制陈述。' if pp['exclaim'] < 2.0 else '允许适度感叹号增强语气。'}{'常用括号补充轻声说明。' if pp['parens'] >= 2.0 else ''}",
        f"5. **词库避坑**：原样本零出现以下 AI 套话，严禁带入：{', '.join(profile['never_used_ai_cliches']) or '无'}",
    ]
    if profile["discourse_markers"]:
        dm_parts = [
            f"{grp}({'/'.join(f'{k}×{v}' for k, v in items.items())})"
            for grp, items in profile["discourse_markers"].items()
        ]
        lines.append(f"6. **连接与语气习惯**：{'; '.join(dm_parts)}")

    if profile["style_exemplars"]:
        lines.append("")
        lines.append("## 3. 原句风格锚点（Few-shot Exemplars）")
        lines.append("改写或起草时，对照以下原句的语感、停顿与克制程度校准输出：")
        for ex in profile["style_exemplars"]:
            lines.append(f"> {ex}")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract a reusable personal Voice DNA profile from writing samples.")
    parser.add_argument("files", nargs="+", help="One or more sample text/Markdown files.")
    parser.add_argument("--name", default="Author Voice", help="Name for the extracted voice profile.")
    parser.add_argument("--output", help="Optional path to save the rendered Markdown (or JSON with --json).")
    parser.add_argument("--json", action="store_true", help="Output structured JSON instead of Markdown.")
    args = parser.parse_args(argv)

    texts: list[str] = []
    for f in args.files:
        p = Path(f)
        if not p.is_file():
            raise FileNotFoundError(f"Sample file not found: {f}")
        texts.append(p.read_text(encoding="utf-8", errors="replace"))

    profile = extract_voice_profile(texts, name=args.name)
    rendered = json.dumps(profile, ensure_ascii=False, indent=2) if args.json else render_profile_markdown(profile)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
        print(f"Saved voice profile to {out_path}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
