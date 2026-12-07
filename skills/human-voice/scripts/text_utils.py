#!/usr/bin/env python3
"""Shared text preprocessing, tokenization, sentence splitting, fact extraction, and line mapping."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
EN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")

_ABBR_PATTERNS = [
    r"\be\.g\.",
    r"\bi\.e\.",
    r"\betc\.",
    r"\bvs\.",
    r"\bDr\.",
    r"\bMr\.",
    r"\bMrs\.",
    r"\bMs\.",
    r"\bProf\.",
    r"\bFig\.",
    r"\bEq\.",
    r"\bRef\.",
    r"\bNo\.",
    r"\bVol\.",
    r"\bInc\.",
    r"\bLtd\.",
    r"\bU\.S\.",
]
ABBR_RE = re.compile("|".join(_ABBR_PATTERNS), re.IGNORECASE)
DECIMAL_OR_VER_RE = re.compile(r"(?:\bv?\d+(?:\.\d+)+|\d+\.\d+)", re.IGNORECASE)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")

# Broad Unicode emoji/pictograph ranges
EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u231A-\u23FF]",
)
VERSION_TOKEN_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)+\b|\bv\d+\.\d+\b", re.IGNORECASE)
DATE_TOKEN_RE = re.compile(
    r"(?:\b\d{4}[-/年]\d{1,2}(?:[-/月]\d{1,2}日?)?|\d{1,2}\s*月\s*\d{1,2}\s*日|\b(?:19|20)\d{2}\b)"
)
NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(%?)")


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


def count_hr_and_emojis(raw_text: str) -> tuple[int, int]:
    """Count markdown horizontal rules (--- / ***) and emoji characters outside fenced code blocks."""
    prose = strip_fenced_code_blocks(raw_text)
    hr_count = sum(1 for ln in prose.splitlines() if re.fullmatch(r"\s*[-*_]{3,}\s*", ln))
    emoji_count = len(EMOJI_RE.findall(prose))
    return hr_count, emoji_count


def extract_fact_tokens(raw_text: str) -> dict[str, set[str]]:
    """
    Extract hard-fact anchors outside fenced code blocks for Fact-Lock diffing:
      - numbers (normalized without thousand separators, ignoring list indices & versions)
      - versions (e.g. v2.4.1, 3.14)
      - dates (e.g. 2026-03, 10 月 15 日, 2026)
      - inline_code (backticked symbols/commands)
    """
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

    dates = {re.sub(r"\s+", "", m) for m in DATE_TOKEN_RE.findall(no_ver)}
    # Remove short month-day sub-matches when full year-month-day already exists (e.g. "2025年12月1日" covers "12月1日")
    dates = {d for d in dates if not any(other != d and other.endswith(d) for other in dates)}

    numbers: set[str] = set()
    for m in NUMBER_TOKEN_RE.finditer(no_ver):
        num_norm = m.group(1).replace(",", "") + m.group(2)
        numbers.add(num_norm)

    return {
        "numbers": numbers,
        "versions": versions,
        "dates": dates,
        "inline_code": inline_code,
    }


def _strip_markdown_noise(line: str) -> str:
    cleaned = MD_IMAGE_RE.sub(lambda m: m.group(1), line)
    cleaned = MD_LINK_RE.sub(lambda m: m.group(1), cleaned)
    cleaned = INLINE_CODE_RE.sub(" CODE ", cleaned)
    cleaned = re.sub(r"^\s{0,3}(?:#{1,6}\s+|>\s*)", "", cleaned)
    return cleaned


def split_sentences(text: str) -> list[str]:
    """Split bilingual text into sentences while protecting decimals, versions, and abbreviations."""
    if not text.strip():
        return []

    protected = text
    placeholders: dict[str, str] = {}

    def _mask(match: re.Match[str]) -> str:
        key = f"__PH_{len(placeholders)}__"
        placeholders[key] = match.group(0)
        return key

    protected = ABBR_RE.sub(_mask, protected)
    protected = DECIMAL_OR_VER_RE.sub(_mask, protected)

    parts = re.split(r"(?<=[。！？；!?…])|(?<=\.)(?=\s|$)|(?:\n+)", protected)
    sentences: list[str] = []
    for raw in parts:
        s = raw.strip()
        if not s:
            continue
        for key, val in placeholders.items():
            s = s.replace(key, val)
        s_clean = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", s).strip()
        if count_tokens(s_clean) == 0:
            continue
        sentences.append(s_clean)
    return sentences


def extract_prose_structure(raw_text: str) -> tuple[list[ParagraphItem], list[SentenceItem], str]:
    """
    Strip fenced code blocks and track original 1-based line numbers for paragraphs and sentences.
    Returns (paragraphs, all_sentences, cleaned_prose_text).
    """
    lines = raw_text.splitlines()
    in_fence = False
    fence_char = ""
    prose_blocks: list[tuple[int, list[str]]] = []
    current_block: list[str] = []
    current_start = 1

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = marker
                if current_block:
                    prose_blocks.append((current_start, current_block))
                    current_block = []
                continue
            elif marker == fence_char:
                in_fence = False
                fence_char = ""
                continue
        if in_fence:
            continue

        if not stripped:
            if current_block:
                prose_blocks.append((current_start, current_block))
                current_block = []
            continue

        if re.fullmatch(r"[-*_]{3,}", stripped) or re.fullmatch(r"\|?[\s:|-]+\|?", stripped):
            continue

        is_bullet_line = bool(re.match(r"^\s*(?:[-*+]|\d+\.)\s+", line))
        if is_bullet_line:
            if current_block:
                prose_blocks.append((current_start, current_block))
                current_block = []
            prose_blocks.append((idx, [line]))
            continue

        if not current_block:
            current_start = idx
        current_block.append(line)

    if current_block:
        prose_blocks.append((current_start, current_block))

    paragraphs: list[ParagraphItem] = []
    all_sentences: list[SentenceItem] = []
    cleaned_chunks: list[str] = []

    for start_line, block_lines in prose_blocks:
        first_line = block_lines[0]
        is_bullet = bool(re.match(r"^\s*(?:[-*+]|\d+\.)\s+", first_line))
        has_bold_lead = bool(
            re.match(r"^\s*(?:[-*+]|\d+\.)\s+\*\*[^*]{1,40}\*\*\s*[:：\-—]", first_line)
            or re.match(r"^\s*\*\*[^*]{1,40}\*\*\s*[:：\-—]", first_line)
        )

        is_heading = bool(re.match(r"^\s{0,3}#{1,6}\s+", first_line)) and len(block_lines) == 1
        cleaned_lines = [_strip_markdown_noise(ln) for ln in block_lines]
        cleaned_block = " ".join(ln.strip() for ln in cleaned_lines if ln.strip())
        if not cleaned_block:
            continue
        if is_heading and count_tokens(cleaned_block) <= 10:
            continue

        cleaned_chunks.append(cleaned_block)
        sent_texts = split_sentences(cleaned_block)
        sent_items: list[SentenceItem] = []
        for s_txt in sent_texts:
            tok = count_tokens(s_txt)
            if tok == 0:
                continue
            item = SentenceItem(
                text=s_txt,
                line_no=start_line,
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

