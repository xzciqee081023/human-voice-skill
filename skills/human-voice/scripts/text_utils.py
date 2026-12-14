#!/usr/bin/env python3
"""Shared text preprocessing, tokenization, sentence splitting, fact extraction, and line mapping."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Iterable

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
EN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")

_ABBR_PATTERNS = [
    r"\be\.g\.",
    r"\bi\.e\.",
    r"\betc\.",
    r"\bet\s+al\.",
    r"\bvs\.",
    r"\bcf\.",
    r"\bDr\.",
    r"\bMr\.",
    r"\bMrs\.",
    r"\bMs\.",
    r"\bProf\.",
    r"\bPh\.D\.",
    r"\bFig\.",
    r"\bEqs?\.",
    r"\bRef\.",
    r"\bSec\.",
    r"\bTab\.",
    r"\bApp\.",
    r"\bNo\.",
    r"\bVol\.",
    r"\bInc\.",
    r"\bLtd\.",
    r"\bSt\.",
    r"\bU\.S\.",
    r"\bU\.K\.",
    r"\b(?:Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec)\.",
    r"\b(?:a|p)\.m\.",
]
ABBR_RE = re.compile("|".join(_ABBR_PATTERNS), re.IGNORECASE)
ELLIPSIS_RE = re.compile(r"\.{3,}")
DECIMAL_OR_VER_RE = re.compile(r"(?:\bv?\d+(?:\.\d+)+|\d+\.\d+)", re.IGNORECASE)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
INLINE_LATEX_RE = re.compile(r"\$(?!\s)(?=[^$\n]*[\\^_{}=<>])[^$\n]+(?<!\s)\$")

# Broad Unicode emoji/pictograph ranges
EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u231A-\u23FF]",
)
VERSION_TOKEN_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)+\b|\bv\d+\.\d+\b", re.IGNORECASE)
_EN_MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
    r"|Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sept?\.?|Oct\.?|Nov\.?|Dec\.?)"
)
DATE_TOKEN_RE = re.compile(
    rf"(?:(?<![A-Za-z0-9_])\d{{4}}[-/年]\d{{1,2}}(?:[-/月]\d{{1,2}}日?)?"
    rf"|(?<![0-9])\d{{1,2}}\s*月\s*\d{{1,2}}\s*日"
    rf"|\b{_EN_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,\s*\d{{4}})?"
    rf"|\b\d{{1,2}}\s+{_EN_MONTH}\s+\d{{4}}\b"
    rf"|\b{_EN_MONTH}\s+\d{{4}}\b"
    rf"|(?<![A-Za-z0-9_])(?:19|20)\d{{2}}年?(?![0-9]))",
    re.IGNORECASE,
)
# Capture optional negative sign (to catch -15% -> +15% flips) and scientific notation
NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(-)?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(%?)"
)
# Bind number + unit pairs (e.g. 500ms, 10MB, -4dB, 28.6%) so unit swaps like 500ms -> 500s are caught
QUANTITY_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])([-+±]?)(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"\s*(?:(ms|us|μs|ns|KB|MB|GB|TB|PB|QPS|TPS|Hz|kHz|MHz|GHz|dB|μm|nm|mm|cm|km|px)\b|(秒|分钟|小时|天|周|月|万|亿|倍|元|美元))"
    r"|(?<![A-Za-z0-9_])([-+±]?)(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(s|m|K)\b",
    re.IGNORECASE,
)


@dataclass
class SentenceItem:
    text: str
    line_no: int
    tokens: int
    cjk_count: int
    en_count: int


@dataclass
class ParagraphItem:
    text: str
    line_no: int
    sentences: list[SentenceItem]
    tokens: int
    is_bullet: bool
    has_bold_lead: bool


def count_tokens(text: str) -> int:
    """Count effective tokens: 1 per CJK char + 1 per alphanumeric word."""
    return len(TOKEN_RE.findall(text))


def count_cjk(text: str) -> int:
    return len(CJK_RE.findall(text))


def count_en_words(text: str) -> int:
    return len(EN_WORD_RE.findall(text))


def detect_language(text: str, lang_arg: str = "auto") -> str:
    if lang_arg in ("zh", "en"):
        return lang_arg
    cjk = count_cjk(text)
    en = count_en_words(text)
    total = cjk + en
    if total == 0:
        return "zh"
    return "zh" if (cjk / total) >= 0.25 else "en"


def strip_fenced_code_blocks(raw_text: str) -> str:
    """Remove fenced ``` / ~~~ code blocks while preserving line structure."""
    out_lines: list[str] = []
    in_fence = False
    fence_char = ""
    for line in raw_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker
                continue
            if marker == fence_char:
                in_fence = False
                fence_char = ""
                continue
        if not in_fence:
            out_lines.append(line)
    return "\n".join(out_lines)


def extract_fenced_code_blocks(raw_text: str) -> list[str]:
    """Extract normalized non-empty fenced code blocks for Fact-Lock integrity checks."""
    blocks: list[str] = []
    in_fence = False
    fence_char = ""
    buf: list[str] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker
                buf = []
                continue
            if marker == fence_char:
                in_fence = False
                fence_char = ""
                body = "\n".join(ln.rstrip() for ln in buf).strip()
                if body:
                    blocks.append(body)
                buf = []
                continue
        if in_fence:
            buf.append(line)
    return blocks


def count_hr_and_emojis(raw_text: str) -> tuple[int, int]:
    """Count markdown horizontal rules (--- / ***) and emoji characters outside fenced code blocks."""
    prose = strip_fenced_code_blocks(raw_text)
    hr_count = sum(1 for ln in prose.splitlines() if re.fullmatch(r"\s*[-*_]{3,}\s*", ln))
    emoji_count = len(EMOJI_RE.findall(prose))
    return hr_count, emoji_count


def extract_fact_tokens(raw_text: str) -> dict[str, set[str]]:
    """
    Extract hard-fact anchors for Fact-Lock diffing:
      - numbers (normalized without thousand separators, preserving negative sign, ignoring dates/versions/list indices)
      - quantities (number + unit pairs like 500ms, 10mb, -4db)
      - versions (e.g. v2.4.1, 3.14.0)
      - dates (CN & EN dates, e.g. 2026-03, 10月15日, March 15, 2026, 2026)
      - inline_code (backticked symbols/commands)
      - code_blocks (short content hashes of fenced code blocks)
    """
    code_blocks_raw = extract_fenced_code_blocks(raw_text)
    code_blocks = {
        f"codeblock#{hashlib.sha1(b.encode('utf-8')).hexdigest()[:8]}"
        for b in code_blocks_raw
    }

    prose = strip_fenced_code_blocks(raw_text)
    inline_code = {m.strip() for m in INLINE_CODE_RE.findall(prose) if m.strip()}

    # Strip list numbering prefixes (e.g. "1. ", "2. "), inline code, and URLs before extracting numbers
    cleaned_lines: list[str] = []
    for ln in prose.splitlines():
        ln_clean = re.sub(r"^\s*\d+\.\s+", "", ln)
        ln_clean = MD_IMAGE_RE.sub(lambda m: m.group(1), ln_clean)
        ln_clean = MD_LINK_RE.sub(lambda m: m.group(1), ln_clean)
        ln_clean = INLINE_CODE_RE.sub(" ", ln_clean)
        cleaned_lines.append(ln_clean)
    cleaned_prose = "\n".join(cleaned_lines)

    versions = {m.lower() for m in VERSION_TOKEN_RE.findall(cleaned_prose)}
    # Mask versions so they don't also get parsed as plain numbers
    no_ver = VERSION_TOKEN_RE.sub(" ", cleaned_prose)

    dates = {re.sub(r"\s+", " ", m).strip().lower() for m in DATE_TOKEN_RE.findall(no_ver)}
    # Normalize Chinese date spacing (e.g. "10 月 15 日" -> "10月15日")
    dates = {re.sub(r"^((?:19|20)\d{2})年$", r"\1", re.sub(r"\s*([年月日])\s*", r"\1", d)) for d in dates}
    # Remove short sub-matches when full date already exists (e.g. "2025年12月1日" covers "12月1日")
    dates = {d for d in dates if not any(other != d and other.endswith(d) for other in dates)}

    # Mask dates BEFORE extracting numbers so shortening "2025年12月1日" -> "12月1日" won't falsely fail on number "2025"
    no_date = DATE_TOKEN_RE.sub(" ", no_ver)

    quantities: set[str] = set()
    for m in QUANTITY_TOKEN_RE.finditer(no_date):
        if m.group(2) is not None:
            sign, val, unit = m.group(1), m.group(2), (m.group(3) or m.group(4))
        else:
            sign, val, unit = m.group(5), m.group(6), m.group(7)
        sign_norm = "-" if sign == "-" else ("±" if sign == "±" else "")
        quantities.add(f"{sign_norm}{val.replace(',', '')}{unit.lower()}")

    numbers: set[str] = set()
    for m in NUMBER_TOKEN_RE.finditer(no_date):
        sign = m.group(1) or ""
        # Treat hyphen inside ranges like "10-20ms" as a range separator, not a negative sign
        if sign == "-" and m.start() > 0 and no_date[m.start() - 1].isdigit():
            sign = ""
        num_norm = sign + m.group(2).replace(",", "") + m.group(3)
        numbers.add(num_norm)

    return {
        "numbers": numbers,
        "quantities": quantities,
        "versions": versions,
        "dates": dates,
        "inline_code": inline_code,
        "code_blocks": code_blocks,
    }


def _strip_markdown_noise(line: str) -> str:
    cleaned = MD_IMAGE_RE.sub(lambda m: m.group(1), line)
    cleaned = MD_LINK_RE.sub(lambda m: m.group(1), cleaned)
    cleaned = INLINE_CODE_RE.sub(" CODE ", cleaned)
    cleaned = INLINE_LATEX_RE.sub(" MATH ", cleaned)
    cleaned = re.sub(r"^\s{0,3}(?:#{1,6}\s+|>\s*)", "", cleaned)
    return cleaned


def split_sentences(text: str) -> list[str]:
    """Split bilingual text into sentences while protecting decimals, versions, ellipses, quotes, and abbreviations."""
    if not text.strip():
        return []

    protected = text
    placeholders: dict[str, str] = {}

    def _mask(match: re.Match[str]) -> str:
        key = f"__PH_{len(placeholders)}__"
        placeholders[key] = match.group(0)
        return key

    protected = ABBR_RE.sub(_mask, protected)
    protected = ELLIPSIS_RE.sub(_mask, protected)
    protected = DECIMAL_OR_VER_RE.sub(_mask, protected)

    parts = re.split(r"(?<=[。！？；!?…])|(?<=\.)(?=\s|$)|(?:\n+)", protected)
    raw_sentences: list[str] = []
    for raw in parts:
        s = raw.strip()
        if not s:
            continue
        # Re-attach stray leading closing quotes/brackets to the previous sentence
        m_close = re.match(r"^([”」』’\"）\)\]]+)(.*)$", s)
        if m_close and raw_sentences:
            raw_sentences[-1] = raw_sentences[-1] + m_close.group(1)
            s = m_close.group(2).strip()
            if not s:
                continue
        raw_sentences.append(s)

    sentences: list[str] = []
    for s in raw_sentences:
        for key, val in placeholders.items():
            s = s.replace(key, val)
        s_clean = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", s).strip()
        if count_tokens(s_clean) == 0:
            continue
        sentences.append(s_clean)
    return sentences


def extract_prose_structure(raw_text: str) -> tuple[list[ParagraphItem], list[SentenceItem], str]:
    """
    Strip fenced code blocks, LaTeX display math blocks, and Markdown tables while
    tracking accurate 1-based line numbers for paragraphs and sentences.
    Returns (paragraphs, all_sentences, cleaned_prose_text).
    """
    lines = raw_text.splitlines()
    in_fence = False
    fence_char = ""
    in_math = False
    prose_blocks: list[tuple[int, list[tuple[int, str]]]] = []
    current_block: list[tuple[int, str]] = []
    current_start = 1

    def _flush() -> None:
        nonlocal current_block
        if current_block:
            prose_blocks.append((current_start, current_block))
            current_block = []

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker
                _flush()
                continue
            elif marker == fence_char:
                in_fence = False
                fence_char = ""
                continue
        if in_fence:
            continue

        # Skip LaTeX display math blocks ($$...$$)
        if stripped == "$$" or (stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) > 2):
            _flush()
            if stripped == "$$":
                in_math = not in_math
            continue
        if stripped.startswith("$$"):
            _flush()
            in_math = True
            continue
        if in_math:
            if stripped.endswith("$$"):
                in_math = False
            continue

        if not stripped:
            _flush()
            continue

        # Skip horizontal rules and Markdown table rows / separator rows
        if (
            re.fullmatch(r"[-*_]{3,}", stripped)
            or re.fullmatch(r"\|?[\s:|-]+\|?", stripped)
            or (stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2)
        ):
            _flush()
            continue

        is_bullet_line = bool(re.match(r"^\s*(?:[-*+]|\d+\.)\s+", line))
        if is_bullet_line:
            _flush()
            prose_blocks.append((idx, [(idx, line)]))
            continue

        if not current_block:
            current_start = idx
        current_block.append((idx, line))

    _flush()

    paragraphs: list[ParagraphItem] = []
    all_sentences: list[SentenceItem] = []
    cleaned_chunks: list[str] = []

    for start_line, block_items in prose_blocks:
        first_line = block_items[0][1]
        is_bullet = bool(re.match(r"^\s*(?:[-*+]|\d+\.)\s+", first_line))
        has_bold_lead = bool(
            re.match(r"^\s*(?:[-*+]|\d+\.)\s+\*\*[^*]{1,40}\*\*\s*[:：\-—]", first_line)
            or re.match(r"^\s*\*\*[^*]{1,40}\*\*\s*[:：\-—]", first_line)
        )

        is_heading = bool(re.match(r"^\s{0,3}#{1,6}\s+", first_line)) and len(block_items) == 1

        # Build cleaned_block while preserving line-start character spans for accurate sentence line_no
        cleaned_parts: list[tuple[int, str]] = []
        for ln_no, raw_ln in block_items:
            c_ln = _strip_markdown_noise(raw_ln).strip()
            if c_ln:
                cleaned_parts.append((ln_no, c_ln))
        if not cleaned_parts:
            continue

        line_spans: list[tuple[int, int, int]] = []
        cursor = 0
        joined_pieces: list[str] = []
        for ln_no, c_ln in cleaned_parts:
            if joined_pieces:
                cursor += 1  # space separator
            start_pos = cursor
            joined_pieces.append(c_ln)
            cursor += len(c_ln)
            line_spans.append((ln_no, start_pos, cursor))

        cleaned_block = " ".join(joined_pieces)
        if is_heading and count_tokens(cleaned_block) <= 10:
            continue

        cleaned_chunks.append(cleaned_block)
        sent_texts = split_sentences(cleaned_block)
        sent_items: list[SentenceItem] = []
        search_from = 0
        for s_txt in sent_texts:
            tok = count_tokens(s_txt)
            if tok == 0:
                continue
            pos = cleaned_block.find(s_txt[: min(len(s_txt), 24)], search_from)
            if pos < 0:
                pos = search_from
            else:
                search_from = pos + 1
            sent_line = start_line
            for ln_no, sp_start, sp_end in line_spans:
                if sp_start <= pos <= sp_end:
                    sent_line = ln_no
                    break
            item = SentenceItem(
                text=s_txt,
                line_no=sent_line,
                tokens=tok,
                cjk_count=count_cjk(s_txt),
                en_count=count_en_words(s_txt),
            )
            sent_items.append(item)
            all_sentences.append(item)

        if sent_items:
            para_tokens = sum(s.tokens for s in sent_items)
            paragraphs.append(
                ParagraphItem(
                    text=cleaned_block,
                    line_no=start_line,
                    sentences=sent_items,
                    tokens=para_tokens,
                    is_bullet=is_bullet,
                    has_bold_lead=has_bold_lead,
                )
            )

    return paragraphs, all_sentences, "\n\n".join(cleaned_chunks)


def mean_std_cv(values: Iterable[float]) -> tuple[float, float, float]:
    nums = list(values)
    if not nums:
        return 0.0, 0.0, 0.0
    n = len(nums)
    avg = sum(nums) / n
    if n < 2 or avg == 0:
        return avg, 0.0, 0.0
    var = sum((x - avg) ** 2 for x in nums) / n
    std = var ** 0.5
    return avg, std, std / avg


def extract_clause_lengths(sentences: list[SentenceItem]) -> list[int]:
    """Split sentences by intra-sentence pause punctuation and return clause token lengths."""
    lengths: list[int] = []
    for s in sentences:
        parts = re.split(r"[，、：,;:]", s.text)
        for part in parts:
            tok = count_tokens(part)
            if tok > 0:
                lengths.append(tok)
    return lengths
