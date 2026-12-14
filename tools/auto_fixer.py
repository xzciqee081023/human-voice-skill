#!/usr/bin/env python3
"""
auto_fixer.py — Test-driven Auto-Loop rewrite engine for human-voice-skill.

Workflow:
  1. Run initial quantified audit (`inspect_with_annotations`).
  2. If already passing all gates, return immediately (0 LLM calls).
  3. Otherwise iterate up to `max_rounds`:
     - Round 1: surgical `build_fix_prompt` + strict raw-prose output rule.
     - Round 2+: targeted Critic feedback from remaining hotspots, Fact-Lock diff,
       Term-Lock misses, and over-humanization warnings.
     - Retain Best-of-N candidate by lowest penalty so a bad round never degrades output.
  4. Return final text, score trajectory, Fact/Term-Lock comparison, and line diff.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable
from urllib import error as url_error
from urllib import request as url_request
from urllib.parse import urlparse

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.inspector_core import (  # noqa: E402
    build_fix_prompt,
    compare_with_report,
    compute_line_diff,
    inspect_with_annotations,
    normalize_lock_terms,
)

SYSTEM_PROMPT = (
    "You are a surgical prose editor. Rewrite drafts to sound like a grounded, "
    "real human writer in the requested register while keeping 100% of facts, "
    "numbers, dates, versions, inline code, and locked terms intact. "
    "Never add hype, emojis, clickbait, or fabricated facts. "
    "Return ONLY the rewritten prose itself — no explanations, no preamble, "
    "and no wrapping markdown code fence."
)

LLMCallable = Callable[[list[dict[str, str]]], str]


def strip_code_fence(text: str) -> str:
    """Strip an outer markdown code fence if the model wrapped the whole output."""
    stripped = text.strip()
    m = re.match(r"^```(?:markdown|md|text|txt)?\s*\n(.*?)\n```\s*$", stripped, re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return stripped


def normalize_chat_endpoint(api_base: str) -> str:
    """Validate http/https base URL and normalize to a /chat/completions endpoint."""
    raw = (api_base or "").strip()
    if not raw:
        raise ValueError("API base URL is required (e.g. https://api.deepseek.com/v1).")
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("API base URL must use http:// or https:// with a valid host.")
    clean = raw.rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def call_openai_compatible(
    messages: list[dict[str, str]],
    *,
    api_base: str,
    api_key: str = "",
    model: str = "deepseek-chat",
    temperature: float = 0.4,
    timeout: float = 90.0,
) -> str:
    """Call an OpenAI-compatible Chat Completions endpoint using stdlib urllib."""
    endpoint = normalize_chat_endpoint(api_base)
    resolved_model = (model or "").strip() or "deepseek-chat"
    payload = {
        "model": resolved_model,
        "messages": messages,
        "temperature": float(temperature),
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    clean_key = (api_key or "").strip()
    if clean_key:
        headers["Authorization"] = f"Bearer {clean_key}"

    parsed_ep = urlparse(endpoint)
    is_loopback = (parsed_ep.hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
    opener = (
        url_request.build_opener(url_request.ProxyHandler({}))
        if is_loopback
        else url_request.build_opener()
    )

    req = url_request.Request(endpoint, data=body, headers=headers, method="POST")
    try:
        with opener.open(req, timeout=float(timeout)) as resp:
            raw_resp = resp.read().decode("utf-8", errors="replace")
    except url_error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:240]
        except Exception:
            err_body = ""
        safe_msg = err_body.replace(clean_key, "***") if clean_key else err_body
        raise RuntimeError(f"LLM endpoint HTTP {exc.code}: {safe_msg or exc.reason}") from None
    except url_error.URLError as exc:
        raise RuntimeError(f"Failed to reach LLM endpoint: {exc.reason}") from None
    except TimeoutError:
        raise RuntimeError("LLM endpoint request timed out.") from None

    try:
        data = json.loads(raw_resp)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON from LLM endpoint: {exc}") from None

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("LLM response missing 'choices'.")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("LLM response contained empty message content.")
    return strip_code_fence(content)


def _count_added_facts(fact_lock: dict[str, Any] | None) -> int:
    if not fact_lock:
        return 0
    added = fact_lock.get("added") or {}
    return sum(len(v) for v in added.values() if isinstance(v, list))


def _candidate_penalty(
    ai_score: float,
    over_score: float,
    fact_passed: bool,
    term_passed: bool,
    added_facts_count: int,
    target_score: float,
    length_delta_pct: float = 0.0,
    preset: str = "general",
) -> float:
    penalty = max(0.0, ai_score - target_score)
    penalty += max(0.0, over_score - 25.0) * 1.5
    if not fact_passed:
        penalty += 50.0
    if not term_passed:
        penalty += 60.0
    penalty += added_facts_count * 12.0
    if length_delta_pct < -50.0:
        penalty += abs(length_delta_pct + 50.0) * 0.8
    return round(penalty, 2)


def build_critic_feedback(
    current_text: str,
    inspection: dict[str, Any],
    comparison: dict[str, Any],
    *,
    preset: str,
    lock_terms: list[str],
    target_score: float,
    rejected_notes: list[str] | None = None,
) -> str:
    """Build a targeted Critic prompt from failed gate items in the previous round."""
    rep = inspection["report"]
    fl = comparison.get("fact_lock") or {"passed": True, "missing": {}, "added": {}}
    tl = rep.get("term_lock") or {"enabled": False, "passed": True, "missing_terms": []}

    lines: list[str] = [
        f"上一版改写未通过【{preset}】门禁验收，请做针对性外科二改：",
        f"- 当前 AI Risk Score: {rep['ai_risk_score']}（目标 <= {target_score}）",
        f"- 当前 Over-Humanization Score: {rep['over_humanization_score']}（目标 <= 25.0）",
        "",
        "### 必须修复的门禁失败项",
    ]

    if rejected_notes:
        lines.append("0. **上一轮尝试已被 Best-of-N 回退（严禁重犯以下错误）**：")
        for note in rejected_notes:
            lines.append(f"   - {note}")

    if not fl.get("passed", True):
        missing = fl.get("missing") or {}
        missing_parts = [f"{k}: {', '.join(v)}" for k, v in missing.items() if v]
        lines.append(f"1. **Fact-Lock 缺失原稿硬事实**（必须补回原文精确值）：{' | '.join(missing_parts)}")

    added = fl.get("added") or {}
    added_parts = [f"{k}: {', '.join(v)}" for k, v in added.items() if v]
    if added_parts:
        lines.append(f"2. **疑似新增未出现数字/版本号**（严禁编造，请删除或还原）：{' | '.join(added_parts)}")

    if tl.get("enabled") and not tl.get("passed", True):
        lines.append(f"3. **Term-Lock 缺失锁定术语**（必须原样保留）：{'、'.join(tl.get('missing_terms', []))}")
    elif lock_terms:
        lines.append(f"- 继续原样保留锁定术语：{'、'.join(lock_terms)}")

    if rep.get("over_humanization_flags"):
        lines.append("- **清除油腻/过度拟人信号**：" + "；".join(rep["over_humanization_flags"]))

    if rep.get("structure_flags"):
        lines.append("- **打散残留结构八股**：" + "；".join(rep["structure_flags"]))

    if rep.get("emotion_flags"):
        lines.append("- **修复情感真实度/去伪抒情**：" + "；".join(rep["emotion_flags"]))

    hotspots = [s for s in inspection.get("sentences", []) if s.get("issues")]
    hotspots.sort(key=lambda s: (0 if s.get("severity") == "high" else 1, -len(s.get("issues", []))))
    if hotspots:
        lines.append("")
        lines.append("### 剩余高危病灶句（请重点重写，干净句子保持不动）")
        for item in hotspots[:6]:
            lines.append(f"- [L{item['line']}] {item['text']}")
            lines.append(f"  - 问题：{'；'.join(item['issues'])}")
            lines.append(f"  - 改法：{item['suggestion']}")

    lines.extend([
        "",
        "### 输出要求（严格遵守）",
        "- 仅输出修改后的完整正文，不要写修改说明、不要加标题前缀、不要用 ```markdown 代码块包裹。",
        "",
        "### 当前待二改版本",
        current_text.strip(),
    ])
    return "\n".join(lines)


def auto_fix_text(
    text: str,
    *,
    preset: str = "general",
    lang: str = "auto",
    lock_terms: str | list[str] | None = None,
    target_score: float = 25.0,
    max_rounds: int = 3,
    llm_callable: LLMCallable | None = None,
    api_base: str = "",
    api_key: str = "",
    model: str = "",
    temperature: float = 0.4,
    timeout: float = 90.0,
) -> dict[str, Any]:
    """Run test-driven Auto-Loop rewrite until all gates pass or max_rounds is reached."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Input text must be a non-empty string.")
    if max_rounds < 1 or max_rounds > 8:
        raise ValueError("max_rounds must be between 1 and 8.")

    terms = normalize_lock_terms(lock_terms)
    initial_insp = inspect_with_annotations(text, preset=preset, lang=lang, lock_terms=terms)
    init_rep = initial_insp["report"]
    init_ai = float(init_rep["ai_risk_score"])
    init_over = float(init_rep["over_humanization_score"])
    init_term_ok = bool(init_rep["term_lock"]["passed"])

    if init_ai <= target_score and init_over <= 25.0 and init_term_ok:
        cmp_same = compare_with_report(text, text, preset=preset, lang=lang, lock_terms=terms)
        return {
            "passed": True,
            "already_passed": True,
            "preset": preset,
            "target_score": target_score,
            "initial_score": init_ai,
            "final_score": init_ai,
            "best_round": 0,
            "rounds": [],
            "final_text": text,
            "comparison": cmp_same,
            "final_inspection": initial_insp,
            "diff": compute_line_diff(text, text),
        }

    if llm_callable is None:
        resolved_base = (api_base or os.environ.get("HV_API_BASE") or os.environ.get("OPENAI_BASE_URL") or "").strip()
        resolved_key = (api_key or os.environ.get("HV_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
        resolved_model = (model or os.environ.get("HV_MODEL") or os.environ.get("OPENAI_MODEL") or "deepseek-chat").strip()

        def _invoke(msgs: list[dict[str, str]]) -> str:
            return call_openai_compatible(
                msgs,
                api_base=resolved_base,
                api_key=resolved_key,
                model=resolved_model,
                temperature=temperature,
                timeout=timeout,
            )

        call_fn: LLMCallable = _invoke
    else:
        call_fn = llm_callable

    best_text = text
    best_insp = initial_insp
    best_cmp = compare_with_report(text, text, preset=preset, lang=lang, lock_terms=terms)
    best_penalty = _candidate_penalty(init_ai, init_over, True, init_term_ok, 0, target_score)
    best_round = 0
    last_rejected_notes: list[str] = []
    rounds_trace: list[dict[str, Any]] = []
    passed_all = False

    for r_idx in range(1, max_rounds + 1):
        if r_idx == 1:
            user_prompt = (
                initial_insp["fix_prompt"]
                + "\n\n### 输出铁律\n仅输出改写后的完整正文，不要输出解释、前缀或 ``` 代码块围栏。"
            )
        else:
            user_prompt = build_critic_feedback(
                best_text,
                best_insp,
                best_cmp,
                preset=preset,
                lock_terms=terms,
                target_score=target_score,
                rejected_notes=last_rejected_notes,
            )

        raw_out = call_fn([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ])
        candidate = strip_code_fence(raw_out)
        if not candidate:
            continue

        cand_insp = inspect_with_annotations(candidate, preset=preset, lang=lang, lock_terms=terms)
        cand_rep = cand_insp["report"]
        cand_cmp = compare_with_report(text, candidate, preset=preset, lang=lang, lock_terms=terms)

        ai_s = float(cand_rep["ai_risk_score"])
        over_s = float(cand_rep["over_humanization_score"])
        fl = cand_cmp.get("fact_lock") or {"passed": True, "added": {}}
        fact_ok = bool(fl.get("passed", True))
        added_cnt = _count_added_facts(fl)
        term_ok = bool(cand_rep["term_lock"]["passed"])
        len_delta = float(cand_cmp.get('length_delta_pct', 0.0))
        penalty = _candidate_penalty(ai_s, over_s, fact_ok, term_ok, added_cnt, target_score, length_delta_pct=len_delta, preset=preset)

        is_better = penalty < best_penalty
        if is_better:
            best_text = candidate
            best_insp = cand_insp
            best_cmp = cand_cmp
            best_penalty = penalty
            best_round = r_idx
            last_rejected_notes = []
        else:
            notes: list[str] = []
            if not fact_ok:
                m_items = [f"{k}: {', '.join(v)}" for k, v in (fl.get("missing") or {}).items() if v]
                notes.append(f"Fact-Lock 缺失原稿硬事实（{'; '.join(m_items)}）")
            if added_cnt > 0:
                a_items = [f"{k}: {', '.join(v)}" for k, v in (fl.get("added") or {}).items() if v]
                notes.append(f"新增了原稿不存在的数值/版本（{'; '.join(a_items)}）")
            if not term_ok:
                miss_t = cand_rep["term_lock"].get("missing_terms") or []
                notes.append(f"Term-Lock 缺失锁定术语（{'、'.join(miss_t)}）")
            if over_s > 25.0:
                notes.append(f"触发油腻/过度拟人告警（Over-Humanization={over_s}）")
            if not notes:
                notes.append(f"综合罚分未优于当前最佳版本（AI={ai_s}, penalty={penalty}）")
            last_rejected_notes = notes

        gate_ok = ai_s <= target_score and over_s <= 25.0 and fact_ok and term_ok and added_cnt == 0
        rounds_trace.append({
            "round": r_idx,
            "ai_risk_score": ai_s,
            "over_humanization_score": over_s,
            "fact_lock_passed": fact_ok,
            "added_facts_count": added_cnt,
            "term_lock_passed": term_ok,
            "verdict": cand_rep["verdict"],
            "penalty": penalty,
            "accepted_as_best": is_better,
        })

        # A passing but rejected candidate cannot certify the text we return.
        if gate_ok and is_better:
            passed_all = True
            break

    return {
        "passed": passed_all,
        "already_passed": False,
        "preset": preset,
        "target_score": target_score,
        "initial_score": init_ai,
        "final_score": float(best_insp["report"]["ai_risk_score"]),
        "best_round": best_round,
        "rounds": rounds_trace,
        "final_text": best_text,
        "comparison": best_cmp,
        "final_inspection": best_insp,
        "diff": compute_line_diff(text, best_text),
    }


EMOTION_REVIEW_SYSTEM_PROMPT = (
    "You are a discerning literary and non-fiction editor evaluating emotional authenticity in prose. "
    "Distinguish genuine embodied emotion, subtext, vulnerability, and restrained stance from AI-generated "
    "performative sentimentality, safe middle-ground flatness, or forced uplifting endings. "
    "Always reply in concise Chinese as a single valid JSON object matching the requested schema, with no extra markdown."
)


def build_emotion_review_prompt(text: str, report: dict[str, Any], preset: str = "general") -> str:
    """Build a concise prompt asking an LLM for nuanced emotional authenticity review."""
    emo = report.get("emotion") or {}
    emo_score = float((report.get("dimensions") or {}).get("emotional_flatness", 0.0))
    flags = "；".join(report.get("emotion_flags") or []) or "无明显规则层情感告警"
    return (
        f"请以资深编辑视角，对下面这篇【{preset}】文稿做「深层情感与共情真实度」评审。\n"
        f"本地量化参考：情感风险分={emo_score}/100（越低越真），具身锚点={emo.get('embodied_anchors', 0)}，"
        f"主观张力={emo.get('stance_friction', 0)}，情绪弧线波动={emo.get('arc_range', 0.0)}，本地标记={flags}。\n\n"
        "重点考察四点：\n"
        "1. 情感是否真正落地到具体动作/感官/细节（Show），还是停留在宣称感动、温暖、震撼（Tell）；\n"
        "2. 态度与情绪是否存在真实的心理摩擦、犹豫或克制锋芒，还是端水四平八稳；\n"
        "3. 段落之间是否有真实的情绪推进弧线，结尾是否强行正能量升华；\n"
        "4. 给出 2-3 条可立即动笔的具体修改建议（不改事实、不编故事）。\n\n"
        "请严格输出一个 JSON 对象，字段如下：\n"
        '{\n'
        '  "authenticity_score": 0到100的整数（越高代表情感越真实有血肉）,\n'
        '  "dominant_tone": "用4-12个中文字概括全文情绪基调",\n'
        '  "summary": "2句以内直指核心的总体情感诊断",\n'
        '  "authentic_moments": ["真正打动人或有真实呼吸感的句子/细节（没有可留空数组）"],\n'
        '  "hollow_moments": ["偏假、空喊抒情或强行端水/升华的地方及原因"],\n'
        '  "rewrite_advice": ["具体可落地的改法建议"]\n'
        '}\n\n'
        "待评审文稿：\n"
        "```markdown\n"
        f"{text.strip()}\n"
        "```"
    )


def parse_emotion_review_json(raw_text: str) -> dict[str, Any]:
    """Extract structured emotion review JSON with graceful fallback on noisy LLM output."""
    cleaned = strip_code_fence(raw_text or "")
    parsed: dict[str, Any] | None = None
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            parsed = obj
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                if isinstance(obj, dict):
                    parsed = obj
            except json.JSONDecodeError:
                parsed = None

    if parsed is None:
        return {
            "authenticity_score": 50,
            "dominant_tone": "待人工复核",
            "summary": cleaned[:300] if cleaned else "模型未返回有效点评。",
            "authentic_moments": [],
            "hollow_moments": [],
            "rewrite_advice": [],
        }

    try:
        auth_score = max(0, min(100, int(round(float(parsed.get("authenticity_score", 50))))))
    except (TypeError, ValueError):
        auth_score = 50

    def _as_str_list(val: Any) -> list[str]:
        if not isinstance(val, list):
            return []
        out: list[str] = []
        for item in val:
            if isinstance(item, dict):
                parts = [f"{v}" for v in item.values() if v]
                if parts:
                    out.append(" — ".join(parts))
            elif item is not None and str(item).strip():
                out.append(str(item).strip())
        return out

    return {
        "authenticity_score": auth_score,
        "dominant_tone": str(parsed.get("dominant_tone") or "未知基调").strip(),
        "summary": str(parsed.get("summary") or "").strip(),
        "authentic_moments": _as_str_list(parsed.get("authentic_moments")),
        "hollow_moments": _as_str_list(parsed.get("hollow_moments")),
        "rewrite_advice": _as_str_list(parsed.get("rewrite_advice")),
    }


def review_emotion_with_llm(
    text: str,
    *,
    preset: str = "general",
    lang: str = "auto",
    llm_callable: LLMCallable | None = None,
    api_base: str = "",
    api_key: str = "",
    model: str = "",
    temperature: float = 0.3,
    timeout: float = 90.0,
) -> dict[str, Any]:
    """Run local emotion audit + optional LLM deep empathy & subtext review."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Input text must be a non-empty string.")

    insp = inspect_with_annotations(text, preset=preset, lang=lang)
    rep = insp["report"]
    user_prompt = build_emotion_review_prompt(text, rep, preset=preset)

    if llm_callable is None:
        resolved_base = (api_base or os.environ.get("HV_API_BASE") or os.environ.get("OPENAI_BASE_URL") or "").strip()
        resolved_key = (api_key or os.environ.get("HV_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
        resolved_model = (model or os.environ.get("HV_MODEL") or os.environ.get("OPENAI_MODEL") or "deepseek-chat").strip()
        raw_out = call_openai_compatible(
            [
                {"role": "system", "content": EMOTION_REVIEW_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            api_base=resolved_base,
            api_key=resolved_key,
            model=resolved_model,
            temperature=temperature,
            timeout=timeout,
        )
    else:
        raw_out = llm_callable([
            {"role": "system", "content": EMOTION_REVIEW_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ])

    review = parse_emotion_review_json(raw_out)
    return {
        "local_emotion_risk": float((rep.get("dimensions") or {}).get("emotional_flatness", 0.0)),
        "local_emotion": rep.get("emotion") or {},
        "local_emotion_flags": rep.get("emotion_flags") or [],
        "review": review,
    }
