#!/usr/bin/env python3
"""
card_svg.py — Pure-Python SVG scorecard generator for human-voice-skill.

Produces static, XSS-safe, GitHub-friendly SVG cards for both single-file audits
and Before -> After rewrite comparisons.
"""

from __future__ import annotations

from typing import Any
from xml.sax.saxutils import escape as xml_escape

DIM_LABELS: list[tuple[str, str]] = [
    ("lexical_cliche", "Lexical Cliche"),
    ("syntax_template", "Syntax Template"),
    ("rhythm_uniformity", "Rhythm Uniformity"),
    ("structural_formula", "Structural Formula"),
    ("abstract_vagueness", "Abstract Vagueness"),
    ("emotional_flatness", "Emotional Flatness"),
]
DEFAULT_WEIGHTS: dict[str, float] = {
    "lexical_cliche": 0.24,
    "syntax_template": 0.18,
    "rhythm_uniformity": 0.17,
    "structural_formula": 0.14,
    "abstract_vagueness": 0.11,
    "emotional_flatness": 0.16,
}


def _score_color(score: float) -> str:
    if score <= 25.0:
        return "#34d399"
    if score <= 45.0:
        return "#fbbf24"
    return "#f87171"


def _badge_colors(passed: bool, warn: bool = False) -> tuple[str, str, str]:
    if passed:
        return ("#064e3b", "#6ee7b7", "#10b981")
    if warn:
        return ("#78350f", "#fcd34d", "#f59e0b")
    return ("#7f1d1d", "#fca5a5", "#ef4444")


def _truncate(text: str, max_len: int = 58) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1] + "…"


def _render_dim_bars(
    dimensions: dict[str, Any],
    start_y: int,
    weights: dict[str, Any] | None = None,
) -> str:
    rows: list[str] = []
    bar_x = 248
    bar_w = 500
    w_map = weights or DEFAULT_WEIGHTS
    for idx, (key, base_label) in enumerate(DIM_LABELS):
        y = start_y + idx * 34
        val = float(dimensions.get(key, 0.0))
        pct = int(round(float(w_map.get(key, DEFAULT_WEIGHTS[key])) * 100))
        label = f"{base_label} ({pct}%)"
        clamped = max(0.0, min(100.0, val))
        fill_w = max(4.0, (clamped / 100.0) * bar_w) if clamped > 0 else 0.0
        col = _score_color(val)
        rows.append(
            f'<text x="36" y="{y + 15}" fill="#cbd5e1" font-size="13" font-weight="600">{xml_escape(label)}</text>'
            f'<rect x="{bar_x}" y="{y + 4}" width="{bar_w}" height="12" rx="6" fill="#1e293b" />'
            + (
                f'<rect x="{bar_x}" y="{y + 4}" width="{fill_w:.1f}" height="12" rx="6" fill="{col}" />'
                if fill_w > 0
                else ""
            )
            + f'<text x="768" y="{y + 15}" fill="#f8fafc" font-size="13" font-family="ui-monospace, Consolas, monospace" text-anchor="end">{val:.1f}</text>'
        )
    return "\n  ".join(rows)


def render_single_card_svg(report: dict[str, Any], *, title: str = "Human-Voice Audit Report") -> str:
    """Render a standalone dark-mode SVG diagnostic card for a single text audit."""
    ai_score = float(report.get("ai_risk_score", 0.0))
    over_score = float(report.get("over_humanization_score", 0.0))
    rhy = report.get("rhythm") or {}
    cv = float(rhy.get("cv", 0.0))
    tokens = int(report.get("total_tokens", 0))
    sents = int(report.get("sentence_count", 0))
    verdict = str(report.get("verdict", "UNKNOWN"))
    preset = str(report.get("preset", "general"))
    lang = str(report.get("language", "auto")).upper()
    tl = report.get("term_lock") or {}
    tl_text = "OFF" if not tl.get("enabled") else ("PASS" if tl.get("passed") else "FAIL")

    passed = verdict.startswith("PASS")
    warn = verdict.startswith("WARN")
    bg_pill, fg_pill, bd_pill = _badge_colors(passed, warn)
    ai_col = _score_color(ai_score)
    over_col = _score_color(over_score)

    safe_title = xml_escape(_truncate(title, 54))
    safe_verdict = xml_escape(verdict)
    safe_meta = xml_escape(f"PRESET: {preset}  |  LANG: {lang}  |  {tokens} TOKENS / {sents} SENTENCES")
    bars_svg = _render_dim_bars(
        report.get("dimensions") or {},
        start_y=222,
        weights=report.get("dimension_weights"),
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="488" viewBox="0 0 860 488" role="img" aria-label="{safe_title}">
  <defs>
    <linearGradient id="hv-bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#111c33"/>
    </linearGradient>
  </defs>
  <rect width="860" height="488" rx="18" fill="url(#hv-bg)" stroke="#1e293b" stroke-width="2"/>
  <rect x="20" y="18" width="820" height="68" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="38" y="47" fill="#f8fafc" font-size="20" font-weight="700" font-family="ui-sans-serif, -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif">{safe_title}</text>
  <text x="38" y="70" fill="#94a3b8" font-size="12" font-family="ui-monospace, Consolas, monospace">{safe_meta}</text>
  <rect x="572" y="34" width="248" height="32" rx="16" fill="{bg_pill}" stroke="{bd_pill}"/>
  <text x="696" y="55" fill="{fg_pill}" font-size="13" font-weight="700" text-anchor="middle" font-family="ui-monospace, Consolas, monospace">{safe_verdict}</text>

  <rect x="20" y="102" width="194" height="86" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="36" y="127" fill="#94a3b8" font-size="12" font-weight="600">AI RISK SCORE</text>
  <text x="36" y="168" fill="{ai_col}" font-size="34" font-weight="800" font-family="ui-monospace, Consolas, monospace">{ai_score:.1f}</text>
  <text x="148" y="168" fill="#64748b" font-size="13" font-family="ui-monospace, Consolas, monospace">/ 100</text>

  <rect x="228" y="102" width="194" height="86" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="244" y="127" fill="#94a3b8" font-size="12" font-weight="600">GREASY / TRY-HARD</text>
  <text x="244" y="168" fill="{over_col}" font-size="34" font-weight="800" font-family="ui-monospace, Consolas, monospace">{over_score:.1f}</text>
  <text x="358" y="168" fill="#64748b" font-size="13" font-family="ui-monospace, Consolas, monospace">/ 100</text>

  <rect x="436" y="102" width="194" height="86" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="452" y="127" fill="#94a3b8" font-size="12" font-weight="600">RHYTHM CV</text>
  <text x="452" y="168" fill="#60a5fa" font-size="34" font-weight="800" font-family="ui-monospace, Consolas, monospace">{cv:.3f}</text>

  <rect x="644" y="102" width="196" height="86" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="660" y="127" fill="#94a3b8" font-size="12" font-weight="600">TERM-LOCK GUARD</text>
  <text x="660" y="168" fill="#e2e8f0" font-size="28" font-weight="800" font-family="ui-monospace, Consolas, monospace">{xml_escape(tl_text)}</text>

  <rect x="20" y="204" width="820" height="232" rx="12" fill="#0f172a" stroke="#1e293b"/>
  {bars_svg}

  <text x="36" y="464" fill="#64748b" font-size="12" font-family="ui-monospace, Consolas, monospace">Generated by human-voice-skill  |  Quantified AI-Writing Diagnostic &amp; Fact/Term-Lock</text>
  <text x="824" y="464" fill="#60a5fa" font-size="12" font-weight="700" text-anchor="end" font-family="ui-monospace, Consolas, monospace">github.com/xzciqee081023/human-voice-skill</text>
</svg>
"""


def render_compare_card_svg(
    compare_res: dict[str, Any],
    after_report: dict[str, Any] | None = None,
    *,
    title: str = "Human-Voice Rewrite Scorecard",
) -> str:
    """Render a Before -> After comparison SVG scorecard with Fact-Lock & Term-Lock badges."""
    b_score = float(compare_res.get("before_score", 0.0))
    a_score = float(compare_res.get("after_score", 0.0))
    delta = float(compare_res.get("delta_score", round(a_score - b_score, 1)))
    delta_str = f"{delta:+.1f}"
    a_verdict = str(compare_res.get("after_verdict", "UNKNOWN"))
    b_over = float(compare_res.get("before_over_humanization", 0.0))
    a_over = float(compare_res.get("after_over_humanization", 0.0))
    cv_b = float(compare_res.get("cv_before", 0.0))
    cv_a = float(compare_res.get("cv_after", 0.0))

    fl = compare_res.get("fact_lock") or {"passed": True, "has_added_numbers": False}
    fl_ok = bool(fl.get("passed", True))
    fl_label = "PASS (100%)" if fl_ok and not fl.get("has_added_numbers") else ("PASS*" if fl_ok else "FAIL")
    fl_col = "#34d399" if fl_ok else "#f87171"

    tl = compare_res.get("term_lock") or {"enabled": False, "passed": True}
    if not tl.get("enabled"):
        tl_label = "OFF"
        tl_col = "#94a3b8"
    elif tl.get("passed"):
        tl_label = f"PASS ({len(tl.get('locked_terms') or [])})"
        tl_col = "#34d399"
    else:
        tl_label = "FAIL"
        tl_col = "#f87171"

    rep = after_report or compare_res.get("after") or {}
    preset = str(rep.get("preset", "general"))
    lang = str(rep.get("language", "auto")).upper()

    passed = a_verdict.startswith("PASS") and fl_ok and (not tl.get("enabled") or bool(tl.get("passed")))
    warn = a_verdict.startswith("WARN")
    bg_pill, fg_pill, bd_pill = _badge_colors(passed, warn)

    safe_title = xml_escape(_truncate(title, 54))
    safe_verdict = xml_escape(a_verdict)
    safe_meta = xml_escape(f"PRESET: {preset}  |  LANG: {lang}  |  GREASY: {b_over:.1f} -> {a_over:.1f}  |  CV: {cv_b:.3f} -> {cv_a:.3f}")
    bars_svg = _render_dim_bars(
        rep.get("dimensions") or {},
        start_y=228,
        weights=rep.get("dimension_weights"),
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="496" viewBox="0 0 860 496" role="img" aria-label="{safe_title}">
  <defs>
    <linearGradient id="hv-cmp-bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#111c33"/>
    </linearGradient>
  </defs>
  <rect width="860" height="496" rx="18" fill="url(#hv-cmp-bg)" stroke="#1e293b" stroke-width="2"/>
  <rect x="20" y="18" width="820" height="68" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="38" y="47" fill="#f8fafc" font-size="20" font-weight="700" font-family="ui-sans-serif, -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif">{safe_title}</text>
  <text x="38" y="70" fill="#94a3b8" font-size="12" font-family="ui-monospace, Consolas, monospace">{safe_meta}</text>
  <rect x="572" y="34" width="248" height="32" rx="16" fill="{bg_pill}" stroke="{bd_pill}"/>
  <text x="696" y="55" fill="{fg_pill}" font-size="13" font-weight="700" text-anchor="middle" font-family="ui-monospace, Consolas, monospace">{safe_verdict}</text>

  <rect x="20" y="102" width="420" height="92" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="38" y="127" fill="#94a3b8" font-size="12" font-weight="600">AI RISK SCORE (BEFORE -> AFTER)</text>
  <text x="38" y="173" fill="#f87171" font-size="36" font-weight="800" font-family="ui-monospace, Consolas, monospace">{b_score:.1f}</text>
  <text x="142" y="171" fill="#64748b" font-size="26" font-weight="700">-&gt;</text>
  <text x="192" y="173" fill="#34d399" font-size="36" font-weight="800" font-family="ui-monospace, Consolas, monospace">{a_score:.1f}</text>
  <rect x="316" y="141" width="104" height="32" rx="8" fill="#064e3b" stroke="#10b981"/>
  <text x="368" y="162" fill="#6ee7b7" font-size="16" font-weight="800" text-anchor="middle" font-family="ui-monospace, Consolas, monospace">{xml_escape(delta_str)}</text>

  <rect x="454" y="102" width="186" height="92" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="472" y="127" fill="#94a3b8" font-size="12" font-weight="600">FACT-LOCK GUARD</text>
  <text x="472" y="171" fill="{fl_col}" font-size="24" font-weight="800" font-family="ui-monospace, Consolas, monospace">{xml_escape(fl_label)}</text>

  <rect x="654" y="102" width="186" height="92" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="672" y="127" fill="#94a3b8" font-size="12" font-weight="600">TERM-LOCK GUARD</text>
  <text x="672" y="171" fill="{tl_col}" font-size="24" font-weight="800" font-family="ui-monospace, Consolas, monospace">{xml_escape(tl_label)}</text>

  <rect x="20" y="210" width="820" height="232" rx="12" fill="#0f172a" stroke="#1e293b"/>
  {bars_svg}

  <text x="36" y="472" fill="#64748b" font-size="12" font-family="ui-monospace, Consolas, monospace">Generated by human-voice-skill  |  After Dimensions Shown Above</text>
  <text x="824" y="472" fill="#60a5fa" font-size="12" font-weight="700" text-anchor="end" font-family="ui-monospace, Consolas, monospace">github.com/xzciqee081023/human-voice-skill</text>
</svg>
"""
