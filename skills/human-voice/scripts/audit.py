#!/usr/bin/env python3
"""
audit.py — Quantified AI-Writing Diagnostic, Over-Humanization Guard,
           Fact-Lock Diff, and Term-Lock Checker (Zero Dependencies, v3.3).

Evaluates prose across 6 AI-risk dimensions (0-100, lower = more human) with preset-aware weights:
  1. lexical_cliche     (default 0.24)
  2. syntax_template    (default 0.18)
  3. rhythm_uniformity  (default 0.17)
  4. structural_formula (default 0.14)
  5. abstract_vagueness (default 0.11)
  6. emotional_flatness (default 0.16)

Plus:
  - over_humanization_score (0-100): guards against try-hard / clickbait / greasy slang
  - fact_lock (on --compare): diffs numbers, quantities (number+unit), versions, dates, inline code, code blocks
  - term_lock (via --lock-terms): enforces word-boundary preservation of domain terminology
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from text_utils import (  # noqa: E402
    SentenceItem,
    count_hr_and_emojis,
    detect_language,
    extract_clause_lengths,
    extract_fact_tokens,
    extract_prose_structure,
    mean_std_cv,
    strip_fenced_code_blocks,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


WEIGHTS: dict[str, float] = {
    "lexical_cliche": 0.24,
    "syntax_template": 0.18,
    "rhythm_uniformity": 0.17,
    "structural_formula": 0.14,
    "abstract_vagueness": 0.11,
    "emotional_flatness": 0.16,
}

PRESET_WEIGHTS: dict[str, dict[str, float]] = {
    "essay": dict(WEIGHTS),
    "social": dict(WEIGHTS),
    "general": dict(WEIGHTS),
    "tech": {
        "lexical_cliche": 0.26,
        "syntax_template": 0.20,
        "rhythm_uniformity": 0.19,
        "structural_formula": 0.15,
        "abstract_vagueness": 0.12,
        "emotional_flatness": 0.08,
    },
    "workplace": {
        "lexical_cliche": 0.26,
        "syntax_template": 0.20,
        "rhythm_uniformity": 0.19,
        "structural_formula": 0.15,
        "abstract_vagueness": 0.12,
        "emotional_flatness": 0.08,
    },
    "academic": {
        "lexical_cliche": 0.27,
        "syntax_template": 0.21,
        "rhythm_uniformity": 0.19,
        "structural_formula": 0.16,
        "abstract_vagueness": 0.13,
        "emotional_flatness": 0.04,
    },
}


def get_weights(preset: str = "general") -> dict[str, float]:
    return dict(PRESET_WEIGHTS.get(preset, WEIGHTS))

# L1 Chinese Clichés (word, severity weight)
ZH_HIGH_CLICHES: list[tuple[str, float]] = [
    ("值得注意的是", 2.0),
    ("需要指出的是", 2.0),
    ("需要看到的是", 1.9),
    ("不可否认的是", 1.8),
    ("综上所述", 2.2),
    ("总而言之", 2.0),
    ("归结起来", 1.8),
    ("一言以蔽之", 1.9),
    ("究其根本", 1.8),
    ("由此可见", 1.8),
    ("由此不难看出", 2.0),
    ("毫无疑问", 1.6),
    ("毋庸置疑", 1.8),
    ("不言而喻", 1.8),
    ("归根结底", 1.6),
    ("在此背景下", 1.8),
    ("不仅如此", 1.5),
    ("换言之", 1.5),
    ("换句话说", 1.5),
    ("不难发现", 1.6),
    ("耐人寻味的是", 1.8),
    ("更深一层来看", 1.8),
    ("从某种意义上讲", 1.7),
    ("从某种意义上说", 1.7),
    ("赋能", 1.8),
    ("抓手", 1.8),
    ("闭环", 1.6),
    ("全链路", 1.8),
    ("生态位", 1.8),
    ("降本增效", 1.7),
    ("深度融合", 1.6),
    ("重塑", 1.4),
    ("颠覆性", 1.6),
    ("里程碑式", 1.7),
    ("新范式", 1.8),
    ("双刃剑", 1.8),
    ("不可或缺", 1.6),
    ("至关重要的作用", 1.9),
    ("保驾护航", 2.0),
    ("对齐颗粒度", 2.0),
    ("形成合力", 1.8),
    ("组合拳", 1.8),
    ("高质量发展", 2.0),
    ("彰显了", 1.8),
    ("深刻叩问", 2.2),
    ("破局密钥", 2.2),
    ("时代车轮", 2.2),
    ("降维打击", 1.9),
    ("抢占心智", 1.8),
    ("抢占用户心智", 1.8),
    ("颗粒度", 1.6),
    ("熵增", 1.8),
    ("时间褶皱", 2.0),
    ("克莱因瓶", 2.0),
    ("破局之道", 1.9),
    ("前所未有的", 1.5),
]

# Scientific / engineering domain terms that are legitimate in academic/tech presets
ZH_DOMAIN_EXEMPT_TERMS: dict[str, re.Pattern[str]] = {
    "熵增": re.compile(r"热力学|孤立系统|最大熵|平衡态|熵变|物理|玻尔兹曼"),
    "闭环": re.compile(r"PID|反馈|控制(?:器|系统)|伺服|回路|稳态|传感器"),
    "颗粒度": re.compile(r"粉体|粉末|烧结|粒径|μm|微米|纳米|冶金|晶粒|细度"),
}

ZH_MID_CLICHES: list[tuple[str, float]] = [
    ("此外", 0.9),
    ("与此同时", 1.1),
    ("显著提升", 1.1),
    ("极大提升", 1.1),
    ("极大地", 1.0),
    ("有效提升", 1.0),
    ("至关重要", 1.1),
    ("显而易见", 1.1),
    ("深远影响", 1.2),
    ("切实可行", 1.1),
    ("全方位", 1.1),
    ("多维度", 1.1),
    ("痛点", 0.9),
    ("瓶颈", 0.8),
    ("契机", 1.0),
    ("底层逻辑", 1.3),
    ("顶层设计", 1.3),
    ("某种程度上", 1.2),
    ("恰恰相反", 1.2),
    ("无形之中", 1.2),
    ("在不知不觉中", 1.3),
    ("潜移默化", 1.2),
    ("稳步推进", 1.3),
    ("打下了坚实基础", 1.6),
    ("按期高质量落地", 1.6),
    ("核心议题", 1.3),
    ("新的解决思路", 1.4),
]

# L1 English Clichés (regex, weight)
EN_HIGH_CLICHES: list[tuple[str, float]] = [
    (r"\bdelve\w*\b", 2.2),
    (r"\btapestry\b", 2.4),
    (r"\btestament\b", 2.2),
    (r"\bbeacon\b", 2.0),
    (r"\bnexus\b", 2.0),
    (r"\bparadigm(?:\s+shift)?\b", 1.9),
    (r"\bsynerg\w+\b", 1.9),
    (r"\bholistic\b", 1.8),
    (r"\bmultifaceted\b", 1.9),
    (r"\bintricate\b", 1.6),
    (r"\bpivotal\b", 1.8),
    (r"\bparamount\b", 1.8),
    (r"\bunderscore[sd]?\b", 1.7),
    (r"\bgroundbreaking\b", 2.0),
    (r"\bgame[- ]changing\b", 2.0),
    (r"\brevolutionize[sd]?\b", 2.0),
    (r"\btransformative\b", 1.8),
    (r"\bcutting[- ]edge\b", 1.7),
    (r"\bseamless(?:ly)?\b", 1.7),
    (r"\bunprecedented\b", 1.7),
    (r"\bin today'?s fast-paced\b", 2.4),
    (r"\bin conclusion\b", 2.0),
    (r"\bit is worth noting\b", 2.0),
    (r"\bhere'?s the thing\b", 1.6),
    (r"\bat its core\b", 1.6),
    (r"\blet that sink in\b", 2.2),
    (r"\brest assured\b", 1.8),
    (r"\bi hope this email finds you well\b", 2.4),
    (r"\bhere'?s the catch\b", 2.0),
    (r"\bthe (?:real )?kicker\b", 1.9),
    (r"\blet'?s unpack\b", 2.0),
    (r"\bsheds?\s+light\s+on\b", 2.0),
    (r"\bquietly\s+reshap\w+\b", 2.0),
    (r"\bstark\s+reminder\b", 1.9),
    (r"\boffers?\s+valuable\s+insights?\s+into\b", 2.0),
    (r"\bbroader\s+(?:implications|landscape)\b", 1.8),
    (r"\bmeaningful\s+progress\s+across\b", 1.9),
    (r"\blaid\s+important\s+groundwork\b", 2.0),
    (r"\bbuilding\s+on\s+this\s+momentum\b", 1.9),
    (r"\baligning\s+cross[- ]functional\s+dependencies\b", 2.0),
    (r"\bwithout\s+trying\s+to\s+reinvent\s+the\s+wheel\b", 1.9),
    (r"\bgets?\s+the\s+fundamentals\s+right\b", 1.8),
]

EN_MID_CLICHES: list[tuple[str, float]] = [
    (r"\bmoreover\b", 1.1),
    (r"\bfurthermore\b", 1.2),
    (r"\badditionally\b", 1.0),
    (r"\bconsequently\b", 1.0),
    (r"\bultimately\b", 1.0),
    (r"\bnotably\b", 1.1),
    (r"\bimportantly\b", 1.0),
    (r"\blandscape\b", 1.2),
    (r"\bfoster\w*\b", 1.2),
    (r"\bharness\w*\b", 1.3),
    (r"\bleverage[sd]?\b", 1.3),
    (r"\bstreamline[sd]?\b", 1.3),
    (r"\belevate[sd]?\b", 1.3),
    (r"\bnuanced\b", 1.2),
    (r"\bcrucial\b", 1.1),
    (r"\bunlock(?:ing)?\b", 1.3),
    (r"\bempower(?:ing|ed|s)?\b", 1.4),
    (r"\brobust\b", 1.0),
    (r"\bproactively\b", 1.1),
    (r"\bdeliverables\b", 1.1),
    (r"\bstakeholders\b", 1.0),
]

# Translationese / stiff academic-report signals (checked conservatively)
ZH_DE_CHAIN_RE = re.compile(r"[^，。！？\n]{2,14}的[^，。！？\n]{2,14}的[^，。！？\n]{2,14}的[^，。！？\n]{2,14}")
ZH_BEI_PASSIVE_RE = re.compile(r"被[^，。！？\n]{1,10}(?:所|进行|予以|加以)")

# Gen-2 Stealth AI signals (Chinese): meta-signposting, op-ed clichés, register clashes
ZH_META_SIGNPOST_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("实事求是/公道地说", re.compile(r"(?:先得|必须)?(?:实事求是|公道|客观|坦白)地说"), 1.6),
    ("并不公道/有失公允", re.compile(r"(?:并|也)?不(?:算|够)?(?:公道|公平|客观)"), 1.5),
    ("最先/同样绕不开", re.compile(r"(?:最先|首先|同样|也)?绕不开(?:的是)?"), 1.6),
    ("分析…前/顺着…往下", re.compile(r"(?:分析|讨论|谈到)[^，。]{1,12}前[，,]|顺着[^，。]{1,16}往下(?:查|看|想|推)"), 1.7),
    ("站在…角度/节点", re.compile(r"站在[^，。]{2,18}(?:角度|节点|立场|高度)(?:上)?(?:看|来说|而言)?"), 1.6),
    ("算有了交代", re.compile(r"算(?:是)?有了(?:一个)?交代"), 1.6),
    ("说白了/说到底", re.compile(r"(?:说白了(?!就是)|说到底)[，,]"), 1.6),
    ("背后折射出", re.compile(r"(?:这)?(?:恰恰|背后)?(?:折射|映射|藏着)出?(?:一个|的)?(?:被长期忽视|其实|是)"), 1.8),
    ("把时间轴拉长/远没有那么简单", re.compile(r"把时间轴拉长|远没有(?:表面|想象中?)那么简单|更有意思的是[，,]|细想之下[，,]"), 1.8),
    ("这也解释了/原因并不复杂", re.compile(r"这也解释了为什么|原因其实并不复杂|一个清晰的分水岭正在显现|正在悄悄失效"), 1.8),
    ("我们常常以为/往往容易被", re.compile(r"我们常常以为[^，。]{2,20}[，,]|往往容易被[^，。]{2,18}吸引"), 1.7),
]

ZH_OPED_CLICHE_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("冷冰冰的解释", re.compile(r"冷冰冰的(?:解释|现实|数字|事实)"), 1.7),
    ("真正让人发凉/刺痛", re.compile(r"(?:真正)?让人(?:发凉|脊背发凉|细思极恐|心惊)的是"), 1.8),
    ("底线失守", re.compile(r"底线(?:彻底)?失守"), 1.5),
    ("从来不是抽象口号", re.compile(r"从来不是(?:一句)?(?:抽象|空洞|遥远)的?(?:口号|概念|条文)"), 1.8),
    ("只有…才算真正", re.compile(r"只有[^，。]{2,26}才算(?:真正)?(?:护住|守住|实现|落地|解决)"), 1.8),
    ("出事只是早晚/拦不住", re.compile(r"(?:出事|爆发|失灵)只是(?:早晚|迟早)(?:的事)?"), 1.5),
    ("跑成了潜规则", re.compile(r"跑成了[^，。]{0,8}潜规则"), 1.5),
    ("潮水退去/分水岭/点亮火", re.compile(r"潮水退去之后|真正的分水岭就在于此|把心里的火点亮|藏在日常里的微小秩序感|重新去画一条属于自己的路"), 1.9),
    ("情绪止痛药/求救信号/隐形税", re.compile(r"情绪止痛药|发出的一种求救信号|支付的隐形税|情绪慰藉|踏实感"), 1.7),
    ("治愈疲惫/更温和的视角", re.compile(r"原来治愈[^，。]{1,10}的[，,]?往往不是|以更温和的视角看待|真正稀缺的并非"), 1.8),
]

ZH_REGISTER_CLASH_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("不用懂…凭常识", re.compile(r"(?:这事)?不用懂[^，。]{1,12}[，,]?(?:凭常识)?(?:就)?能看出"), 1.7),
    ("总该有人…吧？", re.compile(r"总该有人[^？?\n]{1,14}吧[？?]"), 1.6),
    ("说句大白话/单看结果", re.compile(r"说句(?:大白话|实在话)|^单看[^，。]{2,10}[，,]"), 1.4),
]

# Gen-2 Stealth AI signals (English): Claude / GPT modern framing & editorializing
EN_STEALTH_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("tempting to think/assume", re.compile(r"\bit'?s\s+tempting\s+to\s+(?:think|assume|believe)\b", re.I), 2.1),
    ("uncomfortable/hard truth", re.compile(r"\bthe\s+(?:uncomfortable|hard|quiet)\s+(?:truth|irony|reality)\s+(?:is|of)\b", re.I), 2.2),
    ("in practice, though", re.compile(r"\bin\s+practice,\s+(?:though|however)\b", re.I), 1.9),
    ("when you zoom out", re.compile(r"\bwhen\s+you\s+zoom\s+out\b|\bon\s+paper,\b", re.I), 2.0),
    ("real shift/skill isn't", re.compile(r"\bthe\s+(?:real|harder|true)\s+(?:shift|skill|question|challenge|story|part)\s+isn'?t\b", re.I), 2.2),
    ("lost between / swing between", re.compile(r"\bswing\s+between\s+two\s+extremes\b|\blost\s+between\s+(?:those|these)\b", re.I), 2.0),
    ("rarely as simple as", re.compile(r"\brarely\s+as\s+simple\s+as\b|\btakes?\s+priority\s+over\b", re.I), 1.8),
    ("what won me over / easy rec", re.compile(r"\bwhat\s+(?:ultimately|actually)\s+won\s+me\s+over\b|\ban\s+easy\s+recommendation\b", re.I), 2.0),
    ("academic gap/central challenge", re.compile(r"\bremains\s+a\s+central\s+challenge\b|\bto\s+address\s+this\s+gap\b|\bthese\s+observations\s+suggest\b", re.I), 1.9),
    ("as we move into next phase", re.compile(r"\bas\s+we\s+move\s+into\s+the\s+next\s+phase\b|\blooking\s+forward\s+to\s+building\b", re.I), 2.0),
    ("quietly / motion vs progress", re.compile(r"\bquietly\s+gets?\s+\w+\b|\bmotion\s+is\s+not\s+the\s+same\s+thing\s+as\s+progress\b", re.I), 1.9),
]

# Gen-2 L2 Enumeration & Rhetorical-Question Crutch
ZH_COMMUNIQUE_ENUM_RE = re.compile(
    r"(?:对[^，。；\n]{2,18}[，,][^，。；\n]{0,4}){2,}(?:也)?(?:对|追责)[^，。；\n]{2,18}"
    r"|(?:[^，。；\n]{2,8}方[^，。；\n]{4,24}[，,]){2,}[^，。；\n]{2,8}方"
)
PARA_LEAD_TRANSITION_RE = re.compile(
    r"^(?:分析[^，。]{1,12}前|顺着[^，。]{1,18}往下|[^，。]{2,8}之外[，,]|站在[^，。]{2,18}(?:角度|节点)|面对这种|单看[^，。]{2,10}[，,]|上《[^》]{1,16}》这门课|至于[^，。]{2,12}[，,]|反观[^，。]{2,12}|换个角度|更有意思的是|某种程度上|相对务实的做法|回顾过去一年|在产品侧[，,])"
)
PARA_END_CLINCHER_RE = re.compile(
    r"(?:出事只是早晚|拦不住[^。]{1,8}|已行不通|根本谈不上[^。]{2,12}|哪项没算进去都会出故障|真正让人发凉|冷冰冰的解释|才是[^。]{2,12}|护住了[^。]{2,10}|把心里的火点亮|水到渠成|属于自己的路)[。！!]?$"
)
PERSONA_COSPLAY_RE = re.compile(
    r"(?:站在[^，。]{1,10}角度|按[^，。]{1,10}常识|学过[^，。]{1,14}的我|作为一名[^，。]{1,10}|上《[^》]{1,16}》这门课|工程上通常会)"
)

# L2 Syntax Templates: (name, regex, weight, min_hits_before_penalty)
SYNTAX_TEMPLATES: list[tuple[str, re.Pattern[str], float, int]] = [
    ("不仅…而且/更是", re.compile(r"不仅(?:仅)?[^。！？\n]{1,35}(?:更是|而且|还|也)"), 1.8, 2),
    ("不是…而是", re.compile(r"(?:从来|并|早已|往往)?(?:不是|并非)[^。！？\n]{1,32}而是"), 1.7, 2),
    ("不在于…而在于", re.compile(r"(?:真正的(?:问题|挑战|差距)|关键|核心)?不在于[^。！？\n]{1,32}而在于"), 1.8, 2),
    ("与其说…不如说", re.compile(r"与其说[^。！？\n]{1,30}不如说"), 1.8, 2),
    ("一方面…另一方面", re.compile(r"一方面[^。！？\n]{1,45}另一方面"), 2.0, 1),
    ("在…背景下/浪潮下", re.compile(r"在[^，。！？\n]{2,25}的(?:大)?(?:背景|浪潮|趋势|格局|时代)下"), 1.9, 1),
    ("从…到…无一不", re.compile(r"从[^，。！？\n]{1,18}到[^，。！？\n]{1,18}[，,]?(?:无一不|均|都)"), 1.6, 2),
    (
        "三联排比短语",
        re.compile(
            r"(?:提升了|降低了|优化了|增强了|实现了|推动了)[^，。！？\n]{2,14}[，、]"
            r"(?:提升了|降低了|优化了|增强了|实现了|推动了)[^，。！？\n]{2,14}[，、]"
            r"(?:提升了|降低了|优化了|增强了|实现了|推动了)"
        ),
        2.2,
        1,
    ),
    (
        "It's not just X, it's Y",
        re.compile(
            r"\b(?:it|this|what\s+\w+\s+won\s+\w+\s+over)(?:'s| is| isn't| is not| wasn't| was not)\s+(?:not\s+)?(?:just|merely|only|any\s+single)?\b[^.!?\n]{1,65}(?:—|--|;|:|,)\s*it(?:'s| is| was)\b",
            re.I,
        ),
        2.2,
        1,
    ),
    (
        "No X, no Y, no Z triad",
        re.compile(r"\bno\s+[\w\s-]{2,24},\s+no\s+[\w\s-]{2,24},\s+no\s+[\w\s-]{2,24}", re.I),
        2.0,
        1,
    ),
    (
        "Comparative triad (clearer X, tighter Y, sharper Z)",
        re.compile(r"\b\w+er\s+\w+(?:\s+\w+)?,\s+\w+er\s+\w+(?:\s+\w+)?,\s+and\s+\w+er\s+\w+", re.I),
        2.0,
        1,
    ),
    (
        "Trailing -ing inflation",
        re.compile(r",\s*(?:thereby\s+)?(?:highlighting|underscoring|reflecting|demonstrating|signaling|shaping|paving)\s+(?:the\s+)?(?:broader|continued|growing|significant|profound|vital|crucial|future)\b", re.I),
        2.1,
        1,
    ),
    ("Not only ... but also", re.compile(r"\bnot only\b[^.!?\n]{1,55}\bbut(?:\s+also)?\b", re.I), 1.7, 2),
    ("Serves as a testament", re.compile(r"\bserves?\s+as\s+a\s+(?:testament|reminder|beacon)\b", re.I), 2.2, 1),
    ("Plays a crucial/pivotal role", re.compile(r"\bplays?\s+a\s+(?:crucial|pivotal|vital|key)\s+role\b", re.I), 1.9, 1),
    ("Paves the way for", re.compile(r"\bpaves?\s+the\s+way\s+for\b", re.I), 1.9, 1),
    ("From X to Y span", re.compile(r"\bfrom\s+[\w\s-]{2,25}\s+to\s+[\w\s-]{2,25},", re.I), 1.4, 2),
]

# L3 Formulaic Opening / Closing / False-balance signals
OPENING_FORMULA_RE = re.compile(
    r"(?:随着.{2,25}的(?:深入|发展|快速发展|普及|兴起|推进|演进)|在(?:当今|现代|数字化|信息)时代|近年来[，,].{2,20}(?:快速发展|备受关注|展现出)"
    r"|in\s+today'?s\s+(?:rapidly|fast-paced|modern|digital)|in\s+recent\s+years,?\s+.{3,35}(?:has\s+emerged|gained\s+traction))",
    re.IGNORECASE,
)
CLOSING_FORMULA_RE = re.compile(
    r"(?:展望未来|让我们|携手|共同迎接|未来已来|拭目以待|总而言之|综上所述|归根结底|破局之道|点赞收藏|评论区告诉我"
    r"|你(?:下班后)?有什么[^？?\n]{2,18}吗[？?]"
    r"|moving\s+forward|looking\s+ahead|only\s+time\s+will\s+tell|in\s+conclusion"
    r"|by\s+embracing\s+.{2,30}unlock|curious\s+to\s+hear\s+how\s+others|looking\s+forward\s+to\s+building\s+on\s+this\s+momentum)",
    re.IGNORECASE,
)
FALSE_BALANCE_RE = re.compile(
    r"(?:是一把双刃剑|辩证看待|在.{2,15}与.{2,15}之间(?:寻找|取得|找到)(?:真正的)?(?:平衡|破局)|既有机遇也有挑战"
    r"|double-edged\s+sword|strike\s+a\s+balance\s+between|both\s+opportunities\s+and\s+challenges)",
    re.IGNORECASE,
)

# L4 Two-way Grounding: Concrete anchors vs. Empty abstract fluff
ANCHOR_NUMBER_RE = re.compile(
    r"\b\d+(?:\.\d+)?%?(?:\s*(?:ms|s|秒|分钟|小时|天|周|月|年|KB|MB|GB|TB|QPS|TPS|元|美元|万|亿|行|条|次|倍|px))?\b"
)
ANCHOR_VERSION_OR_TECH_RE = re.compile(
    r"(?:\bv\d+\.\d+(?:\.\d+)?\b|[A-Z][A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+|\b(?:HTTP|SQL|SELECT|Redis|Kafka|CUDA|API|P99|P95|OOM|CPU|GPU|F1|BLEU|BERT|Transformer)\b)"
)
ANCHOR_QUOTE_OR_TIME_RE = re.compile(
    r"(?:「[^」]{2,25}」|“[^”]{2,25}”|\"[^\"]{2,30}\"|昨天|上周|周[一二三四五六日天]|\d{4}[-/年]\d{1,2}|去年|凌晨|昨晚|前天|那天|半夜|夏天|冬天)"
)
ANCHOR_SENSORY_OR_CONCRETE_RE = re.compile(
    r"(?:拧断|生锈|报错|卡死|排队|下雨|淋雨|地铁|地下室|咖啡|桌角|键盘|屏幕|发烫|掉电|噪音|售后|退货|白名单|工单|对账单|螺丝|书架"
    r"|cracked|stalled|crashed|pager|logged|rebalance|refund|invoice|coffee|rain|subway|desk|keyboard|battery|noise|ticket)",
    re.IGNORECASE,
)
ANCHOR_FIRST_PERSON_RE = re.compile(
    r"(?:我(?:们)?|自己|当时|踩过|排查|发现|删掉|砍掉|搞砸|\bI\b|\bwe\b|\bmy\b|\bour\b)",
    re.IGNORECASE,
)
ANCHOR_ACADEMIC_CONDITION_RE = re.compile(
    r"(?:消融实验|基线|对照组|数据集|样本量|置信区间|标准差|误差|过拟合|收敛|显存|吞吐|延迟|局限性"
    r"|ablation|baseline|dataset|sample|confidence\s+interval|p\s*[<≤=]\s*0\.\d+|std|limitation|latency|epoch)",
    re.IGNORECASE,
)

ZH_EMPTY_FLUFF_WORDS = [
    "格局", "生态", "维度", "体系", "层面", "路径", "态势", "潜能",
    "合力", "效能", "协同", "抓手", "闭环", "机制", "赋能", "重构",
    "升级", "趋势", "优化", "价值", "门槛", "效率", "体验", "变革",
]
EN_EMPTY_FLUFF_RE = re.compile(
    r"\b(?:ecosystem|synergy|framework|paradigm|potential|transformation|optimization|innovation|solution|strategy|efficiency|visibility|resilience|scalability)\b",
    re.IGNORECASE,
)

# L6 Emotion Authenticity & Affect Arc (v3.3)
ZH_PERFORMATIVE_EMOTION_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("令人动容/震撼", re.compile(r"(?:令|让)人(?:动容|深思|唏嘘|震撼|感动不已|倍感欣慰|感慨万千|心疼不已)"), 2.2),
    ("直击心灵/触动心弦", re.compile(r"直击心灵|触动心弦|击中内心|泛起涟漪|涌起一股暖流|心里一暖"), 2.3),
    ("温暖而有力量", re.compile(r"温暖而有力量|温柔而坚定|内心深处|灵魂深处|传递温度|注入温暖|治愈人心"), 2.3),
    ("唤起共鸣/情绪价值", re.compile(r"唤起共鸣|引发(?:强烈)?共鸣|满满的幸福感|情绪价值|热泪盈眶|满怀期待|痛并快乐着"), 2.1),
    ("播种/照亮/温度", re.compile(r"埋下一颗(?:希望的)?种子|照亮前行的路|效率与温度之间|真实痛感|情感缺失的挑战"), 2.1),
    ("冷冰冰/让人发凉", re.compile(r"冷冰冰的(?:解释|现实|数字)|(?:真正)?让人(?:发凉|脊背发凉|刺痛|心惊)的是"), 2.0),
]

EN_PERFORMATIVE_EMOTION_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("deeply moving / heartstrings", re.compile(r"\b(?:deeply|profoundly)\s+moving\b|\btugs?\s+at\s+the\s+heartstrings\b", re.I), 2.3),
    ("strikes a chord / resonates", re.compile(r"\bstrikes?\s+a\s+(?:deep\s+)?chord\b|\bresonates?\s+(?:deeply|with\s+us)\b", re.I), 2.1),
    ("poignant / bittersweet reminder", re.compile(r"\b(?:poignant|bittersweet)\s+reminder\b|\bspeaks?\s+to\s+the\s+human\s+spirit\b", re.I), 2.3),
    ("heartfelt / fills with sense of", re.compile(r"\bheartfelt\s+tribute\b|\bfills?\s+(?:one|us|you)\s+with\s+(?:a\s+)?(?:profound\s+)?sense\s+of\b", re.I), 2.2),
    ("warmth and hope / shared humanity", re.compile(r"\bwarmth\s+and\s+hope\b|\bquietly\s+devastating\b|\bshared\s+humanity\b|\buniversal\s+human\s+experience\b", re.I), 2.2),
]

ZH_FORCED_UPLIFT_RE = re.compile(
    r"温暖前行|向阳而生|不负韶华|拥抱(?:未来|变化|希望|新技术)|星辰大海|微光"
    r"|治愈(?:了)?(?:所有|一切|疲惫)|只要心怀希望|终将(?:迎来|绽放)|一起(?:前行|成长|奔赴)"
    r"|让生活更有温度|找到属于自己的(?:光|方向|答案|路)|打动人心|温暖人心|守住独立思考的底线"
)
EN_FORCED_UPLIFT_RE = re.compile(
    r"\bbrighter\s+future\b|\bbeacon\s+of\s+hope\b|\bembrace\s+the\s+journey\b|\bsilver\s+lining\b"
    r"|\bstep\s+forward\s+with\s+(?:hope|confidence|clarity)\b"
    r"|\bremind(?:s|ing)?\s+us\s+(?:all\s+)?(?:what\s+it\s+means\s+to\s+be\s+human|to\s+stay\s+hopeful)\b",
    re.I,
)

ZH_EMBODIED_EMOTION_RE = re.compile(
    r"笑出来|笑出声|发呆|叹气|叹了口气|愣了一下|愣住|一紧|鼻酸|发紧|出汗|手抖|睡不着|失眠"
    r"|松了口气|犯嘀咕|憋着|皱眉|咬牙|眼红|心慌|心虚|反胃|发麻|抓狂|崩溃|哭笑不得|没忍住|忍不住"
    r"|闷得慌|发胀|夹头|坐不住"
)
EN_EMBODIED_EMOTION_RE = re.compile(
    r"\b(?:laughed|chuckled|sighed|froze|flinched|stared|groaned|winced|shrugged|cringed|grinned|muttered"
    r"|stomach\s+dropped|heart\s+sank|couldn't\s+sleep|burned\s+out)\b",
    re.I,
)

ZH_STANCE_FRICTION_RE = re.compile(
    r"说实话|老实说|老实讲|后悔|懊恼|懒得|受不了|讨厌|嫌弃|庆幸|居然|偏偏|怪不得|没想到|差点"
    r"|算了|罢了|其实我|我不太|我不喜欢|挺烦|好笑的是|丢人|亏得|白跑|没白走|拧巴|笨拙|傻事|倒霉"
    r"|骂两句|吐槽|憋屈|心疼|舍不得|不甘心|尴尬|心累|嫌麻烦|硬着头皮|硬伤|逆向淘汰|架空|侥幸|较真"
    r"|推诿|烧掉|差得很远|死磕|实在|偏心|责任在我|低估了|高估了|空等|吃掉"
)
EN_STANCE_FRICTION_RE = re.compile(
    r"\b(?:honestly|frankly|annoyed|frustrated|embarrassed|weirdly|oddly|regretted|hated|dreaded"
    r"|bugged\s+me|drove\s+me\s+crazy|caught\s+me\s+off\s+guard|to\s+my\s+surprise|couldn't\s+bring\s+myself"
    r"|part\s+of\s+me|guilty|awkward|stubborn|relieved|disappointed|skeptical|doubtful|unfair|ridiculous"
    r"|absurd|messy|hesitation|pressured|ugly|bother|telling\s+the\s+truth)\b",
    re.I,
)

ZH_POS_AFFECT = (
    "笑", "松了口气", "庆幸", "没白走", "舒服", "好在", "痛快", "踏实", "高兴", "开心",
    "喜欢", "自在", "轻松", "欣慰", "暖", "希望", "美好", "顺利", "稳住",
)
ZH_NEG_AFFECT = (
    "烦", "后悔", "闷", "胀", "痛", "累", "发呆", "叹气", "反胃", "焦虑", "崩溃",
    "拧巴", "倒霉", "亏", "难受", "怕", "慌", "失望", "憋屈", "嫌", "骂", "硬伤",
    "推诿", "侥幸", "失眠", "睡不着", "发凉", "刺痛",
)
EN_POS_AFFECT_RE = re.compile(
    r"\b(?:laughed|chuckled|grinned|relieved|glad|liked|loved|enjoyed|calm|nice|good|truth|warm|hope|better)\b",
    re.I,
)
EN_NEG_AFFECT_RE = re.compile(
    r"\b(?:annoyed|frustrated|embarrassed|regretted|hated|dreaded|groaned|winced|cringed|broke|broken"
    r"|messy|ugly|hesitation|pressured|afraid|worried|tired|burned\s+out|failed|hang|hung|pain|stuck)\b",
    re.I,
)


def _score_emotion(
    paragraphs: list[Any],
    sentences: list[SentenceItem],
    total_tokens: int,
    preset: str = "general",
) -> tuple[float, dict[int, list[str]], list[str], dict[str, Any]]:
    """Score emotional authenticity (0=genuine/natural, 100=hollow/performative/flat)."""
    if total_tokens == 0 or not sentences:
        return 0.0, {}, [], {
            "performative_hits": 0,
            "forced_uplift": False,
            "embodied_anchors": 0,
            "stance_friction": 0,
            "authentic_density_per_100_tok": 0.0,
            "arc_range": 0.0,
            "mean_intensity": 0.0,
            "paragraph_arc": [],
        }

    per_sent: dict[int, list[str]] = {}
    performative_hits = 0
    performative_weight = 0.0

    for idx, s in enumerate(sentences):
        txt = s.text
        hits: list[str] = []
        for label, pat, w in ZH_PERFORMATIVE_EMOTION_PATTERNS:
            if pat.search(txt):
                performative_hits += 1
                performative_weight += w
                hits.append(f"标贴式伪抒情({label})")
        for label, pat, w in EN_PERFORMATIVE_EMOTION_PATTERNS:
            if pat.search(txt):
                performative_hits += 1
                performative_weight += w
                hits.append(f"Performative emotion ({label})")
        if hits:
            per_sent[idx] = hits

    full_text = "\n".join(s.text for s in sentences)
    embodied_count = len(ZH_EMBODIED_EMOTION_RE.findall(full_text)) + len(EN_EMBODIED_EMOTION_RE.findall(full_text))
    stance_count = len(ZH_STANCE_FRICTION_RE.findall(full_text)) + len(EN_STANCE_FRICTION_RE.findall(full_text))

    forced_uplift = False
    if len(sentences) >= 3:
        tail_text = " ".join(s.text for s in sentences[-2:])
        if ZH_FORCED_UPLIFT_RE.search(tail_text) or EN_FORCED_UPLIFT_RE.search(tail_text):
            forced_uplift = True

    # Build per-paragraph emotional arc
    non_bullet_paras = [p for p in paragraphs if not p.is_bullet]
    if not non_bullet_paras:
        non_bullet_paras = list(paragraphs)

    para_arc: list[dict[str, Any]] = []
    for p_idx, p in enumerate(non_bullet_paras, start=1):
        ptxt = p.text
        pos_hits = sum(ptxt.count(w) for w in ZH_POS_AFFECT) + len(EN_POS_AFFECT_RE.findall(ptxt))
        neg_hits = sum(ptxt.count(w) for w in ZH_NEG_AFFECT) + len(EN_NEG_AFFECT_RE.findall(ptxt))
        p_emb = len(ZH_EMBODIED_EMOTION_RE.findall(ptxt)) + len(EN_EMBODIED_EMOTION_RE.findall(ptxt))
        p_stance = len(ZH_STANCE_FRICTION_RE.findall(ptxt)) + len(EN_STANCE_FRICTION_RE.findall(ptxt))
        p_perf = sum(1 for _, pat, _ in ZH_PERFORMATIVE_EMOTION_PATTERNS if pat.search(ptxt)) + sum(
            1 for _, pat, _ in EN_PERFORMATIVE_EMOTION_PATTERNS if pat.search(ptxt)
        )
        raw_total = pos_hits + neg_hits + p_emb + p_stance
        valence = 0.0 if raw_total == 0 else max(-1.0, min(1.0, (pos_hits - neg_hits) / max(raw_total, 2)))
        scale = max(p.tokens / 60.0, 1.0)
        intensity = min(1.0, (pos_hits + neg_hits + p_emb * 1.4 + p_stance * 1.2) / (3.2 * scale))
        if p_perf > 0 and p_emb == 0 and p_stance == 0:
            arc_label = "表演性抒情"
        elif valence <= -0.25:
            arc_label = "负向张力"
        elif valence >= 0.25:
            arc_label = "正向松弛"
        elif intensity >= 0.22:
            arc_label = "克制起伏"
        else:
            arc_label = "中性平直"
        clean_snip = " ".join(ptxt.split())
        snippet = clean_snip[:34] + ("…" if len(clean_snip) > 34 else "")
        para_arc.append({
            "paragraph": p_idx,
            "line": p.line_no,
            "valence": round(valence, 2),
            "intensity": round(intensity, 2),
            "label": arc_label,
            "snippet": snippet,
        })

    valences = [item["valence"] for item in para_arc]
    intensities = [item["intensity"] for item in para_arc]
    arc_range = round((max(valences) - min(valences)) if len(valences) >= 2 else 0.0, 2)
    mean_intensity = round((sum(intensities) / len(intensities)) if intensities else 0.0, 2)

    per_100 = max(total_tokens / 100.0, 1.0)
    authentic_density = (embodied_count * 1.6 + stance_count * 1.3 + mean_intensity * 1.2) / per_100

    flags: list[str] = []
    if performative_hits:
        flags.append(f"标贴式伪抒情/情绪空喊 ({performative_hits} 处)")
    if forced_uplift:
        flags.append("强行正能量/鸡汤包饺子收尾")

    if preset == "academic":
        flatness_risk = 0.0
    elif preset in ("tech", "workplace"):
        if total_tokens >= 180 and embodied_count == 0 and stance_count == 0 and arc_range < 0.15 and mean_intensity < 0.08:
            flatness_risk = 28.0
        else:
            flatness_risk = 0.0
    else:
        if total_tokens < 80:
            flatness_risk = 6.0 if (embodied_count + stance_count) == 0 else 0.0
        elif authentic_density >= 1.2:
            flatness_risk = 4.0
        elif authentic_density >= 0.6:
            flatness_risk = 4.0 + ((1.2 - authentic_density) / 0.6) * 14.0
        else:
            flatness_risk = 18.0 + ((0.6 - authentic_density) / 0.6) * 30.0
        if len(para_arc) >= 3 and arc_range < 0.2 and mean_intensity < 0.12 and (embodied_count + stance_count) <= 1:
            flatness_risk += 10.0
            flags.append("安全区情感扁平（缺乏具身细节与主观张力）")

    perf_density = performative_weight / per_100
    perf_penalty = min(65.0, perf_density * 18.0 + performative_hits * 11.0)
    uplift_penalty = 22.0 if forced_uplift else 0.0

    score = min(100.0, round(max(0.0, flatness_risk + perf_penalty + uplift_penalty), 1))
    meta = {
        "performative_hits": performative_hits,
        "forced_uplift": forced_uplift,
        "embodied_anchors": embodied_count,
        "stance_friction": stance_count,
        "authentic_density_per_100_tok": round(authentic_density, 2),
        "arc_range": arc_range,
        "mean_intensity": mean_intensity,
        "paragraph_arc": para_arc,
    }
    return score, per_sent, flags, meta


# Over-humanization / Clickbait / Greasy slang guards (v3.2 expanded for XHS & LinkedIn-bro)
ZH_GREASY_MARKERS: list[tuple[str, float]] = [
    ("家人们", 2.4),
    ("宝子们", 2.4),
    ("谁懂啊", 2.4),
    ("绝绝子", 2.5),
    ("yyds", 2.0),
    ("懂的都懂", 2.0),
    ("直接原地", 2.0),
    ("天花板", 1.8),
    ("智商税", 1.8),
    ("彻底被治愈", 2.2),
    ("99%的人", 2.2),
    ("千万别再", 1.8),
    ("建议收藏", 2.0),
    ("点赞收藏", 2.0),
    ("干货满满", 2.0),
    ("纯干货", 2.0),
    ("闭眼冲", 2.2),
    ("直接封神", 2.2),
    ("直接给整不会了", 2.2),
    ("说白了就是", 1.2),
    ("讲真", 1.3),
    ("真的会谢", 2.2),
    ("一整个爱住", 2.3),
    ("狠狠拿捏", 2.3),
    ("按头安利", 2.3),
    ("血泪教训", 1.9),
    ("听劝", 1.8),
    ("避坑清单", 1.9),
    ("亲测有效", 1.9),
    ("直接抄作业", 2.0),
]
# Architectural / literal ceiling context exempts "天花板" from greasy slang penalty
ZH_LITERAL_CEILING_RE = re.compile(r"吊顶|层高|脑门|楼板|刷漆|灯槽|墙壁|屋顶|石膏板|装修")

EN_GREASY_MARKERS: list[tuple[str, float]] = [
    (r"\bfolks\b", 1.5),
    (r"\blet'?s be real\b", 1.7),
    (r"\bspoiler alert\b", 1.8),
    (r"\bmind[- ]blown\b", 2.0),
    (r"\btrust me on this\b", 1.8),
    (r"\bgame over\b", 1.6),
    (r"\bunpopular opinion\s*:", 2.2),
    (r"\bhot take\b", 2.0),
    (r"\bread that again\.", 2.4),
    (r"\bhere'?s the brutal truth\b", 2.2),
    (r"\bmoves? the needle\b", 1.8),
    (r"\bdrop your thoughts below\b", 2.2),
    (r"\bagree\?", 1.8),
    (r"\b10x\b", 1.7),
]


@dataclass
class SentenceFinding:
    line: int
    text: str
    score: float
    issues: list[str]
    suggestion: str


def _score_lexical(
    sentences: list[SentenceItem], total_tokens: int, preset: str = "general"
) -> tuple[float, dict[int, list[str]]]:
    per_sent: dict[int, list[str]] = {}
    weighted_hits = 0.0
    high_hits = 0
    full_text = "\n".join(s.text for s in sentences)

    for idx, s in enumerate(sentences):
        hits: list[str] = []
        txt = s.text
        for word, w in ZH_HIGH_CLICHES:
            cnt = txt.count(word)
            if not cnt:
                continue
            # Exempt genuine scientific/engineering domain terms in academic/tech context
            domain_pat = ZH_DOMAIN_EXEMPT_TERMS.get(word)
            if domain_pat and preset in ("academic", "tech") and domain_pat.search(full_text):
                continue
            weighted_hits += w * cnt
            high_hits += cnt
            hits.append(f"套话词「{word}」")
        for word, w in ZH_MID_CLICHES:
            cnt = txt.count(word)
            if not cnt:
                continue
            # Neutral engineering/academic words shouldn't penalize real tech/academic prose
            if preset in ("academic", "tech") and word in ("瓶颈", "此外"):
                continue
            weighted_hits += w * cnt
            hits.append(f"高频填充词「{word}」")
        for pat, w in EN_HIGH_CLICHES:
            matches = re.findall(pat, txt, re.IGNORECASE)
            if matches:
                weighted_hits += w * len(matches)
                high_hits += len(matches)
                hits.append(f"AI cliché '{matches[0]}'")
        for pat, w in EN_MID_CLICHES:
            matches = re.findall(pat, txt, re.IGNORECASE)
            if matches:
                if preset in ("academic", "tech") and matches[0].lower() in ("robust", "furthermore"):
                    continue
                weighted_hits += w * len(matches)
                hits.append(f"AI filler '{matches[0]}'")

        if ZH_DE_CHAIN_RE.search(txt):
            weighted_hits += 1.2
            hits.append("翻译腔长定语链(“的”字连环)")
        if len(ZH_BEI_PASSIVE_RE.findall(txt)) >= 2:
            weighted_hits += 1.2
            hits.append("生硬被字句堆砌")

        for label, pat, w in ZH_META_SIGNPOST_PATTERNS:
            if pat.search(txt):
                weighted_hits += w
                high_hits += 1
                hits.append(f"元叙事垫话({label})")
        for label, pat, w in ZH_OPED_CLICHE_PATTERNS:
            if pat.search(txt):
                weighted_hits += w
                high_hits += 1
                hits.append(f"二阶专栏警句({label})")
        for label, pat, w in ZH_REGISTER_CLASH_PATTERNS:
            if pat.search(txt):
                weighted_hits += w
                hits.append(f"语域割裂({label})")
        for label, pat, w in EN_STEALTH_PATTERNS:
            if pat.search(txt):
                weighted_hits += w
                high_hits += 1
                hits.append(f"Gen-2 stealth framing ({label})")

        if hits:
            per_sent[idx] = hits

    effective_scale = total_tokens / 100.0 if total_tokens <= 1200 else 12.0 + (total_tokens - 1200) / 220.0
    denom = max(effective_scale, 1.0)
    density = weighted_hits / denom
    raw_penalty = min(40.0, high_hits * 7.5)
    score = min(100.0, round(density * 14.0 + raw_penalty * 0.55, 1))
    return score, per_sent


def _score_syntax(sentences: list[SentenceItem], total_tokens: int) -> tuple[float, dict[int, list[str]]]:
    per_sent: dict[int, list[str]] = {}
    template_matches: dict[str, list[tuple[int, float]]] = {}
    em_dash_sents = 0

    for idx, s in enumerate(sentences):
        for label, pat, w, _ in SYNTAX_TEMPLATES:
            if pat.search(s.text):
                template_matches.setdefault(label, []).append((idx, w))
        if ZH_COMMUNIQUE_ENUM_RE.search(s.text):
            weighted_hits_extra = 2.6
            per_sent.setdefault(idx, []).append("通稿式全量平铺枚举")
            template_matches.setdefault("__communique__", []).append((idx, weighted_hits_extra))
        elif s.text.count("，") + s.text.count("、") >= 5 and re.search(r"(?:对|吊销|处以|处罚|责令|严禁|查验)", s.text):
            per_sent.setdefault(idx, []).append("长串并列枚举句")
            template_matches.setdefault("__communique__", []).append((idx, 1.9))
        if "——" in s.text or "—" in s.text:
            em_dash_sents += 1

    # Detect two-sentence English contrast pair: "... isn't X. It's Y."
    for idx in range(len(sentences) - 1):
        s1 = sentences[idx].text
        s2 = sentences[idx + 1].text
        if re.search(r"\b(?:isn'?t|is not|aren'?t|wasn'?t)\b", s1, re.I) and re.match(r"^(?:It'?s|It is|They'?re|It was)\b", s2):
            template_matches.setdefault("Cross-sentence isn't X. It's Y.", []).append((idx, 2.2))

    weighted_hits = 0.0
    hit_count = 0
    threshold_map = {label: min_hits for label, _, _, min_hits in SYNTAX_TEMPLATES}
    threshold_map["__communique__"] = 1
    threshold_map["Cross-sentence isn't X. It's Y."] = 1

    for label, occs in template_matches.items():
        if label == "__communique__":
            for _, w in occs:
                weighted_hits += w
                hit_count += 1
            continue
        min_hits = threshold_map[label]
        allowed = 0 if min_hits <= 1 else max(1, total_tokens // 400)
        if len(occs) > allowed:
            for idx, w in occs:
                weighted_hits += w
                hit_count += 1
                per_sent.setdefault(idx, []).append(f"模板句式({label})")

    q_indices = [idx for idx, s in enumerate(sentences) if s.text.endswith(("？", "?"))]
    if len(sentences) >= 12 and len(q_indices) >= 3:
        weighted_hits += (len(q_indices) - 1) * 1.4
        hit_count += len(q_indices) - 1
        for idx in q_indices[:3]:
            per_sent.setdefault(idx, []).append("设问自答换段拐杖")

    if len(sentences) >= 5 and em_dash_sents >= 3 and em_dash_sents / len(sentences) >= 0.35:
        weighted_hits += min(4.5, em_dash_sents * 0.9)
        hit_count += 1
        flagged_dash = 0
        for idx, s in enumerate(sentences):
            if "——" in s.text or "—" in s.text:
                per_sent.setdefault(idx, []).append("破折号(—)高频滥用")
                flagged_dash += 1
                if flagged_dash >= 3:
                    break
    elif len(sentences) >= 4 and em_dash_sents / len(sentences) > 0.35:
        weighted_hits += 1.5

    effective_scale = total_tokens / 120.0 if total_tokens <= 1200 else 10.0 + (total_tokens - 1200) / 220.0
    denom = max(effective_scale, 1.0)
    score = min(100.0, round((weighted_hits / denom) * 18.0 + min(34.0, hit_count * 7.5) * 0.45, 1))
    return score, per_sent


def _score_rhythm(sentences: list[SentenceItem], paragraphs: list[Any], preset: str) -> tuple[float, float, dict[str, Any]]:
    lengths = [s.tokens for s in sentences]
    avg_len, std_len, cv = mean_std_cv(lengths)

    if len(lengths) < 4:
        return 12.0, round(cv, 3), {
            "avg_sentence_tokens": round(avg_len, 1),
            "std_sentence_tokens": round(std_len, 1),
            "cv": round(cv, 3),
            "max_uniform_run": len(lengths),
            "paragraph_cv": 0.0,
            "cv_hacked": False,
        }

    # Anti-CV-hacking guard: detect when a few tiny <=6 token interjections ("没错。"/"真的吗？")
    # artificially inflate CV while the remaining body sentences are highly uniform.
    body_lengths = [x for x in lengths if x > 6]
    short_interjections = len(lengths) - len(body_lengths)
    _, _, body_cv = mean_std_cv(body_lengths)
    cv_hacked = False
    effective_cv = cv
    if short_interjections >= 2 and len(body_lengths) >= 4 and (cv - body_cv) >= 0.25 and body_cv < 0.28:
        cv_hacked = True
        effective_cv = body_cv

    target_cv = 0.34 if preset == "academic" else (0.38 if preset == "workplace" else 0.44)
    if effective_cv >= target_cv:
        cv_risk = max(0.0, 10.0 - (effective_cv - target_cv) * 40.0)
    else:
        gap = target_cv - effective_cv
        cv_risk = min(75.0, 10.0 + (gap / target_cv) * 68.0)

    if cv_hacked:
        cv_risk = min(85.0, cv_risk + 20.0)

    uniform_run = 1
    max_uniform_run = 1
    for i in range(1, len(lengths)):
        prev = max(lengths[i - 1], 1)
        if abs(lengths[i] - prev) <= max(3.0, prev * 0.25):
            uniform_run += 1
            max_uniform_run = max(max_uniform_run, uniform_run)
        else:
            uniform_run = 1

    run_penalty = max(0.0, (max_uniform_run - 3) * 8.0)

    para_lengths = [p.tokens for p in paragraphs if not p.is_bullet]
    _, _, para_cv = mean_std_cv(para_lengths)
    para_penalty = 0.0
    if len(para_lengths) >= 5 and para_cv < 0.28:
        para_penalty = 22.0 if para_cv < 0.22 else 14.0

    lang_is_en = bool(sentences and sum(s.en_count for s in sentences) > sum(s.cjk_count for s in sentences))
    long_sent_threshold = 28.0 if lang_is_en else 36.0
    runon_penalty = 0.0
    if preset != "academic" and len(lengths) >= 8 and avg_len > long_sent_threshold:
        runon_penalty = min(26.0, (avg_len - long_sent_threshold) * 2.2)

    long_sent_ratio = sum(1 for x in lengths if x >= 55) / max(len(lengths), 1)
    if preset != "academic" and len(lengths) >= 8 and long_sent_ratio >= 0.22:
        runon_penalty += min(16.0, long_sent_ratio * 48.0)

    clause_lengths = extract_clause_lengths(sentences)
    _, _, clause_cv = mean_std_cv(clause_lengths)
    clause_penalty = 0.0
    if preset != "academic" and len(lengths) >= 10 and avg_len > 30.0 and clause_cv < 0.44:
        clause_penalty = min(16.0, (0.44 - clause_cv) * 85.0)

    score = min(100.0, round(cv_risk + run_penalty + para_penalty + runon_penalty + clause_penalty, 1))
    meta = {
        "avg_sentence_tokens": round(avg_len, 1),
        "std_sentence_tokens": round(std_len, 1),
        "cv": round(cv, 3),
        "body_cv": round(body_cv, 3),
        "cv_hacked": cv_hacked,
        "clause_cv": round(clause_cv, 3),
        "max_uniform_run": max_uniform_run,
        "paragraph_cv": round(para_cv, 3),
    }
    return score, round(cv, 3), meta


def _score_structure(
    raw_text: str, paragraphs: list[Any], sentences: list[SentenceItem], total_tokens: int, cv_hacked: bool = False
) -> tuple[float, list[str]]:
    if not paragraphs:
        return 0.0, []

    flags: list[str] = []
    score = 0.0

    if cv_hacked:
        score += 22.0
        flags.append("短句插桩伪造节奏波动 (正文句长高度均质)")

    bullet_tokens = sum(p.tokens for p in paragraphs if p.is_bullet)
    bold_lead_count = sum(1 for p in paragraphs if p.has_bold_lead)
    bullet_ratio = bullet_tokens / max(total_tokens, 1)

    if bold_lead_count >= 3:
        score += min(42.0, bold_lead_count * 10.0)
        flags.append(f"加粗小标题列表轰炸 ({bold_lead_count} 处)")
    elif bullet_ratio > 0.55 and len(paragraphs) >= 4:
        score += 24.0
        flags.append(f"列表占比过高 ({int(bullet_ratio * 100)}%)")

    prose = strip_fenced_code_blocks(raw_text)
    bold_spans = len(re.findall(r"\*\*[^*\n]{2,35}\*\*", prose))
    if total_tokens >= 100 and (bold_spans / (total_tokens / 100.0)) >= 3.0 and bold_lead_count < 3:
        score += 14.0
        flags.append(f"高频无节制加粗 ({bold_spans} 处)")

    hr_count, _ = count_hr_and_emojis(raw_text)
    if hr_count >= 3:
        score += 14.0
        flags.append(f"段间分割线滥用 ({hr_count} 条)")

    if sentences:
        head_text = " ".join(s.text for s in sentences[:2])
        if OPENING_FORMULA_RE.search(head_text):
            score += 24.0
            flags.append("宏大背景套话开场")

        tail_text = " ".join(s.text for s in sentences[-2:])
        if CLOSING_FORMULA_RE.search(tail_text):
            score += 24.0
            flags.append("机械升华/总结套话收尾")

    full_text = "\n".join(s.text for s in sentences)
    fb_hits = len(FALSE_BALANCE_RE.findall(full_text))
    if fb_hits:
        score += min(24.0, fb_hits * 16.0)
        flags.append("端水式强行平衡表达")

    seq_starters = sum(
        1
        for p in paragraphs
        if re.match(r"^(?:首先|其次|再次|最后|此外|另外|First(?:ly)?|Second(?:ly)?|Finally|Moreover|Furthermore)\b", p.text, re.I)
    )
    if seq_starters >= 3:
        score += min(20.0, seq_starters * 6.0)
        flags.append(f"序列过渡词开段过多 ({seq_starters} 段)")

    lead_meta_count = sum(1 for p in paragraphs if not p.is_bullet and PARA_LEAD_TRANSITION_RE.search(p.text))
    non_bullet_paras = [p for p in paragraphs if not p.is_bullet]
    if lead_meta_count >= 4 or (len(non_bullet_paras) >= 5 and lead_meta_count / len(non_bullet_paras) >= 0.4):
        score += min(28.0, lead_meta_count * 6.0)
        flags.append(f"段首承上启下八股化 ({lead_meta_count}/{len(non_bullet_paras)} 段)")

    para_lengths = [p.tokens for p in non_bullet_paras if p.tokens >= 40]
    _, _, para_cv = mean_std_cv(para_lengths)
    if len(para_lengths) >= 5 and para_cv < 0.28:
        score += 14.0
        flags.append(f"段落字数高度均质/豆腐块结构 (para_CV={para_cv:.2f})")

    clincher_count = sum(1 for p in non_bullet_paras if p.sentences and PARA_END_CLINCHER_RE.search(p.sentences[-1].text))
    if clincher_count >= 3:
        score += min(20.0, clincher_count * 5.0)
        flags.append(f"段末连环警句定调 ({clincher_count} 段)")

    persona_hits = PERSONA_COSPLAY_RE.findall(full_text)
    if len(persona_hits) >= 2:
        score += min(22.0, len(persona_hits) * 7.0)
        flags.append(f"贴标式人设打卡 ({len(persona_hits)} 处)")

    if sentences:
        em_dash_sents = sum(1 for s in sentences if "——" in s.text or "—" in s.text)
        if len(sentences) >= 5 and em_dash_sents >= 3 and em_dash_sents / len(sentences) >= 0.35:
            score += 10.0
            flags.append(f"破折号(—)高频滥用 ({em_dash_sents}/{len(sentences)} 句)")

    if sentences and CLOSING_FORMULA_RE.search(sentences[-1].text) is None:
        tail = sentences[-1].text
        if re.search(
            r"从来不是|只有.{2,24}才算真正|破局之道|只有.{2,28}才能在.{2,20}之间"
            r"|拼的不再是.+而是|真正的分水岭就在于此|水到渠成|依然生活在那场.+余波之中|新的解决思路",
            tail,
        ):
            score += 18.0
            flags.append("高阶专栏感悟式升华结尾")

    return min(100.0, round(score, 1)), flags


def _score_vagueness(sentences: list[SentenceItem], total_tokens: int, preset: str) -> tuple[float, dict[str, Any]]:
    if total_tokens == 0:
        return 0.0, {"anchor_density_per_100_tok": 0.0, "fluff_density_per_100_tok": 0.0}

    full_text = "\n".join(s.text for s in sentences)
    num_hits = len(ANCHOR_NUMBER_RE.findall(full_text))
    tech_hits = len(ANCHOR_VERSION_OR_TECH_RE.findall(full_text))
    quote_time_hits = len(ANCHOR_QUOTE_OR_TIME_RE.findall(full_text))
    sensory_hits = len(ANCHOR_SENSORY_OR_CONCRETE_RE.findall(full_text))
    fp_hits = len(ANCHOR_FIRST_PERSON_RE.findall(full_text))
    acad_hits = len(ANCHOR_ACADEMIC_CONDITION_RE.findall(full_text))

    zh_fluff = sum(full_text.count(w) for w in ZH_EMPTY_FLUFF_WORDS)
    en_fluff = len(EN_EMPTY_FLUFF_RE.findall(full_text))
    fluff_hits = zh_fluff + en_fluff

    if preset == "academic":
        raw_anchors = num_hits * 1.1 + tech_hits * 1.0 + acad_hits * 1.3 + quote_time_hits * 0.6
    elif preset in ("essay", "social"):
        raw_anchors = (
            num_hits * 0.65
            + quote_time_hits * 1.3
            + sensory_hits * 1.4
            + min(fp_hits, 6) * 0.8
            + tech_hits * 0.7
        )
    else:
        raw_anchors = (
            num_hits * 1.0
            + tech_hits * 0.9
            + quote_time_hits * 1.1
            + sensory_hits * 1.0
            + min(fp_hits, 6) * 0.7
        )

    per_100 = max(total_tokens / 100.0, 1.0)
    anchor_density = raw_anchors / per_100
    fluff_density = fluff_hits / per_100

    if anchor_density >= 2.0:
        base_risk = 5.0
    elif anchor_density >= 1.0:
        base_risk = 20.0 - (anchor_density - 1.0) * 15.0
    else:
        base_risk = min(72.0, 20.0 + (1.0 - anchor_density) * 52.0)

    if preset == "academic":
        fluff_mult, fluff_threshold = 5.0, 2.0
    elif preset == "tech":
        fluff_mult, fluff_threshold = 9.0, 1.4
    else:
        fluff_mult, fluff_threshold = 13.0, 0.9
    fluff_penalty = max(0.0, (fluff_density - fluff_threshold) * fluff_mult)

    score = min(100.0, round(max(0.0, base_risk + fluff_penalty), 1))
    return score, {
        "anchor_density_per_100_tok": round(anchor_density, 2),
        "fluff_density_per_100_tok": round(fluff_density, 2),
        "numbers": num_hits,
        "tech_or_proper": tech_hits,
        "quotes_or_time": quote_time_hits,
        "sensory_concrete": sensory_hits,
        "first_person": fp_hits,
    }


def _score_over_humanization(
    raw_text: str, sentences: list[SentenceItem], total_tokens: int, preset: str
) -> tuple[float, list[str]]:
    """Detect over-corrected / clickbait / greasy slang / emoji & exclamation spam."""
    if total_tokens == 0:
        return 0.0, []

    full_text = "\n".join(s.text for s in sentences)
    flags: list[str] = []
    weighted = 0.0

    for word, w in ZH_GREASY_MARKERS:
        cnt = full_text.count(word)
        if not cnt:
            continue
        # Do not flag literal architectural "天花板" (ceiling) as greasy internet slang
        if word == "天花板" and ZH_LITERAL_CEILING_RE.search(full_text):
            continue
        weighted += w * cnt
        flags.append(f"油腻/营销号词「{word}」x{cnt}")

    for pat, w in EN_GREASY_MARKERS:
        hits = re.findall(pat, full_text, re.I)
        if hits:
            weighted += w * len(hits)
            flags.append(f"Over-casual '{hits[0]}' x{len(hits)}")

    exclaims = full_text.count("!") + full_text.count("！")
    exclaim_per_1k = exclaims / max(total_tokens / 1000.0, 0.1)
    if preset == "academic" and exclaims >= 1:
        weighted += exclaims * 3.0
        flags.append(f"学术文本严禁感叹号 ({exclaims} 处)")
    elif exclaim_per_1k >= 12.0 and exclaims >= 3:
        weighted += (exclaim_per_1k - 8.0) * 0.45
        flags.append(f"感叹号过密 ({exclaims} 处)")

    _, emojis = count_hr_and_emojis(raw_text)
    if preset == "academic" and emojis >= 1:
        weighted += emojis * 4.0
        flags.append(f"学术文本含 Emoji ({emojis} 个)")
    elif emojis >= 4:
        weighted += emojis * 0.9
        flags.append(f"Emoji 轰炸 ({emojis} 个)")

    frag_run = 0
    max_frag_run = 0
    for s in sentences:
        if s.tokens <= 6:
            frag_run += 1
            max_frag_run = max(max_frag_run, frag_run)
        else:
            frag_run = 0
    if max_frag_run >= 5:
        weighted += (max_frag_run - 4) * 1.8
        flags.append(f"连续极短碎句口播体 ({max_frag_run} 句)")

    denom = max(total_tokens / 150.0, 1.0)
    score = min(100.0, round((weighted / denom) * 16.0, 1))
    return score, flags


def _verdict_label(ai_score: float, over_score: float, term_lock_ok: bool = True) -> str:
    if not term_lock_ok:
        return "FAIL (Term-Lock violation)"
    if over_score > 45.0 and ai_score <= 45.0:
        return "FAIL (Over-humanized / Clickbait)"
    if ai_score <= 25.0:
        if over_score > 25.0:
            return "WARN (Over-humanized / Try-hard)"
        return "PASS (Human-like)"
    if ai_score <= 45.0:
        return "WARN (Mild AI trace)"
    return "FAIL (Heavy AI trace)"


def _suggest_fix(issues: list[str]) -> str:
    joined = " ".join(issues)
    tips: list[str] = []
    if "标贴式伪抒情" in joined or "Performative emotion" in joined:
        tips.append("删掉直接宣称感动/温暖的抽象情绪标签，改用具体动作、微表情或场景细节让读者自己感受")
    if "元叙事垫话" in joined or "贴标" in joined or "Gen-2 stealth" in joined:
        tips.append("砍掉段首预告、自报家门或二阶隐蔽铺垫，直接切入实质观点与具体事实")
    if "二阶专栏警句" in joined:
        tips.append("删掉替读者感慨的警句点题，事实讲清即停")
    if "语域割裂" in joined:
        tips.append("统一为克制书面语，删除突兀口语或反问")
    if "通稿式" in joined or "并列枚举" in joined:
        tips.append("只留服务论点的核心事实，删去全量罗列")
    if "设问自答" in joined:
        tips.append("把自问自答改写为直接陈述推进")
    if "套话词" in joined or "cliché" in joined or "filler" in joined or "填充词" in joined:
        tips.append("删去空洞过渡/黑话，改用具体动作或数据")
    if "翻译腔" in joined or "被字句" in joined:
        tips.append("拆开长定语链，改成顺畅主动短句")
    if "模板句式" in joined or "Trailing -ing" in joined:
        tips.append("拆掉固定对偶/排比或尾随意义升华分句，直接下判断")
    if "破折号" in joined:
        tips.append("删掉多余破折号，改用句号或逗号直接断句")
    if not tips:
        tips.append("精简修辞并调整句子长短节奏")
    return "；".join(tips)


def check_term_lock(raw_text: str, lock_terms: list[str]) -> dict[str, Any]:
    """
    Verify every locked domain/academic term is preserved:
      - ASCII alphanumeric terms use word boundaries (prevents 'RAG' matching 'DRAG')
        and case-insensitive matching for mixed-case English nouns (e.g. 'Agent' matches 'agent').
      - CJK or symbol-containing terms (e.g. '注意力机制', 'GB/T 30354-2013') use exact substring matching.
    """
    if not lock_terms:
        return {"enabled": False, "passed": True, "locked_terms": [], "missing_terms": []}
    missing: list[str] = []
    for t in lock_terms:
        if re.fullmatch(r"[A-Za-z0-9_-]+", t):
            flags = 0 if (t.isupper() and len(t) >= 2) else re.IGNORECASE
            pat = rf"(?<![A-Za-z0-9_]){re.escape(t)}(?![A-Za-z0-9_])"
            if not re.search(pat, raw_text, flags):
                missing.append(t)
        else:
            if t not in raw_text:
                missing.append(t)
    return {
        "enabled": True,
        "passed": len(missing) == 0,
        "locked_terms": lock_terms,
        "missing_terms": missing,
    }


def analyze_text(
    text: str,
    lang: str = "auto",
    preset: str = "general",
    top_n: int | None = 5,
    lock_terms: list[str] | None = None,
) -> dict[str, Any]:
    resolved_lang = detect_language(text, lang)
    paragraphs, sentences, _ = extract_prose_structure(text)
    total_tokens = sum(s.tokens for s in sentences)
    term_lock = check_term_lock(text, lock_terms or [])
    weights = get_weights(preset)

    if total_tokens == 0:
        return {
            "language": resolved_lang,
            "preset": preset,
            "total_tokens": 0,
            "sentence_count": 0,
            "paragraph_count": 0,
            "ai_risk_score": 0.0,
            "over_humanization_score": 0.0,
            "verdict": "PASS (Empty/No prose)" if term_lock["passed"] else "FAIL (Term-Lock violation)",
            "dimensions": {k: 0.0 for k in weights},
            "dimension_weights": weights,
            "rhythm": {
                "avg_sentence_tokens": 0.0,
                "std_sentence_tokens": 0.0,
                "cv": 0.0,
                "max_uniform_run": 0,
                "paragraph_cv": 0.0,
            },
            "grounding": {"anchor_density_per_100_tok": 0.0, "fluff_density_per_100_tok": 0.0},
            "emotion": {
                "performative_hits": 0,
                "forced_uplift": False,
                "embodied_anchors": 0,
                "stance_friction": 0,
                "authentic_density_per_100_tok": 0.0,
                "arc_range": 0.0,
                "mean_intensity": 0.0,
                "paragraph_arc": [],
            },
            "structure_flags": [],
            "emotion_flags": [],
            "over_humanization_flags": [],
            "term_lock": term_lock,
            "top_findings": [],
            "sentence_issues": {},
        }

    lex_score, lex_hits = _score_lexical(sentences, total_tokens, preset=preset)
    syn_score, syn_hits = _score_syntax(sentences, total_tokens)
    rhy_score, _, rhy_meta = _score_rhythm(sentences, paragraphs, preset)
    str_score, str_flags = _score_structure(
        text, paragraphs, sentences, total_tokens, cv_hacked=bool(rhy_meta.get("cv_hacked"))
    )
    vag_score, vag_meta = _score_vagueness(sentences, total_tokens, preset)
    emo_score, emo_hits, emo_flags, emo_meta = _score_emotion(paragraphs, sentences, total_tokens, preset=preset)
    over_score, over_flags = _score_over_humanization(text, sentences, total_tokens, preset)

    dims = {
        "lexical_cliche": lex_score,
        "syntax_template": syn_score,
        "rhythm_uniformity": rhy_score,
        "structural_formula": str_score,
        "abstract_vagueness": vag_score,
        "emotional_flatness": emo_score,
    }
    base_total = sum(dims[k] * weights[k] for k in weights)

    # Gen-2 smooth-stealth synergy: catch prose that has zero concrete grounding AND uniform rhythm
    # (even if it dodges Gen-1 banned words), without penalizing concrete human prose.
    stealth_synergy = 0.0
    if base_total < 35.0:
        if vag_score >= 55.0 and rhy_score >= 30.0:
            stealth_synergy += min(14.0, (vag_score - 45.0) * 0.25 + (rhy_score - 25.0) * 0.15)
        elif lex_score >= 25.0 and vag_score >= 30.0:
            stealth_synergy += min(10.0, (lex_score - 20.0) * 0.15 + (vag_score - 25.0) * 0.12)

    total_score = min(100.0, round(base_total + stealth_synergy, 1))

    sentence_issues: dict[int, list[str]] = {}
    findings: list[SentenceFinding] = []
    for idx, s in enumerate(sentences):
        issues = lex_hits.get(idx, []) + syn_hits.get(idx, []) + emo_hits.get(idx, [])
        if not issues:
            continue
        sentence_issues[idx] = issues
        sent_score = round(
            len(issues) * 15.0
            + (
                10.0
                if any(
                    k in i
                    for i in issues
                    for k in ("套话词", "模板", "cliché", "通稿", "专栏警句", "元叙事", "Gen-2 stealth", "标贴式伪抒情", "Performative emotion")
                )
                else 0.0
            ),
            1,
        )
        findings.append(
            SentenceFinding(
                line=s.line_no,
                text=s.text[:140] + ("…" if len(s.text) > 140 else ""),
                score=sent_score,
                issues=issues,
                suggestion=_suggest_fix(issues),
            )
        )
    findings.sort(key=lambda f: f.score, reverse=True)
    selected_findings = findings if (top_n is None or top_n <= 0) else findings[:top_n]

    return {
        "language": resolved_lang,
        "preset": preset,
        "total_tokens": total_tokens,
        "sentence_count": len(sentences),
        "paragraph_count": len(paragraphs),
        "ai_risk_score": total_score,
        "over_humanization_score": over_score,
        "verdict": _verdict_label(total_score, over_score, term_lock["passed"]),
        "dimensions": dims,
        "dimension_weights": weights,
        "rhythm": rhy_meta,
        "grounding": vag_meta,
        "emotion": emo_meta,
        "structure_flags": str_flags,
        "emotion_flags": emo_flags,
        "over_humanization_flags": over_flags,
        "term_lock": term_lock,
        "top_findings": [asdict(f) for f in selected_findings],
        "sentence_issues": sentence_issues,
    }


_ZH_SIMPLE_NUMS = {
    "1": "一", "2": "二", "3": "三", "4": "四", "5": "五",
    "6": "六", "7": "七", "8": "八", "9": "九", "10": "十",
}


def compute_fact_lock(before_text: str, after_text: str) -> dict[str, Any]:
    """Compare hard fact anchors (numbers, quantities, versions, dates, inline code, code blocks) between Before and After."""
    bf = extract_fact_tokens(before_text)
    af = extract_fact_tokens(after_text)

    # Allow cross-matching when full date covers short month-day (e.g. "2025年12月1日" vs "12月1日")
    missing_dates = sorted(
        d for d in (bf["dates"] - af["dates"])
        if not any(ad.endswith(d) or d.endswith(ad) for ad in af["dates"])
    )
    added_dates = sorted(
        d for d in (af["dates"] - bf["dates"])
        if not any(bd.endswith(d) or d.endswith(bd) for bd in bf["dates"])
    )

    # Cross-match "3.10" (numbers) <-> "v3.10" (versions) so adding/removing a 'v' prefix doesn't false-fail
    af_ver_bare = {v.lstrip("v") for v in af["versions"]}
    bf_ver_bare = {v.lstrip("v") for v in bf["versions"]}

    raw_missing_nums = bf["numbers"] - af["numbers"]
    missing_numbers: list[str] = []
    for n in sorted(raw_missing_nums):
        if n in af_ver_bare:
            continue
        # Allow legitimate small-integer Arabic -> Chinese numeral rewrite (e.g. "3天" -> "三天")
        zh_equiv = _ZH_SIMPLE_NUMS.get(n)
        if zh_equiv and zh_equiv in after_text:
            continue
        missing_numbers.append(n)

    added_numbers = sorted(n for n in (af["numbers"] - bf["numbers"]) if n not in bf_ver_bare)
    missing_versions = sorted(v for v in (bf["versions"] - af["versions"]) if v.lstrip("v") not in af["numbers"])
    added_versions = sorted(v for v in (af["versions"] - bf["versions"]) if v.lstrip("v") not in bf["numbers"])

    # Quantities (number+unit): ignore if covered by simple Arabic->Chinese numeral with same unit (e.g. "3天" -> "三天")
    missing_quantities: list[str] = []
    for q in sorted(bf["quantities"] - af["quantities"]):
        m_q = re.match(r"^(\d+)(.+)$", q)
        if m_q and m_q.group(1) in _ZH_SIMPLE_NUMS and f"{_ZH_SIMPLE_NUMS[m_q.group(1)]}{m_q.group(2)}" in after_text:
            continue
        missing_quantities.append(q)
    added_quantities = sorted(af["quantities"] - bf["quantities"])

    missing_code_blocks = sorted(bf["code_blocks"] - af["code_blocks"])
    added_code_blocks = sorted(af["code_blocks"] - bf["code_blocks"])
    # Do not flag newly backticked inline code if the exact token already appeared in before_text
    added_inline_code = sorted(c for c in (af["inline_code"] - bf["inline_code"]) if c not in before_text)

    missing = {
        "numbers": missing_numbers,
        "quantities": missing_quantities,
        "versions": missing_versions,
        "dates": missing_dates,
        "inline_code": sorted(bf["inline_code"] - af["inline_code"]),
        "code_blocks": missing_code_blocks,
    }
    added = {
        "numbers": added_numbers,
        "quantities": added_quantities,
        "versions": added_versions,
        "dates": added_dates,
        "inline_code": added_inline_code,
        "code_blocks": added_code_blocks,
    }
    has_missing = any(missing.values())
    has_added = any(added[k] for k in ("numbers", "quantities", "versions", "dates", "code_blocks"))
    return {
        "passed": not has_missing,
        "has_added_numbers": has_added,
        "missing": missing,
        "added": added,
    }


def compare_reports(
    before: dict[str, Any],
    after: dict[str, Any],
    before_text: str = "",
    after_text: str = "",
) -> dict[str, Any]:
    delta_total = round(after["ai_risk_score"] - before["ai_risk_score"], 1)
    dim_deltas = {k: round(after["dimensions"][k] - before["dimensions"][k], 1) for k in WEIGHTS}
    b_tok = max(before["total_tokens"], 1)
    len_delta_pct = round(((after["total_tokens"] - before["total_tokens"]) / b_tok) * 100.0, 1)
    fact_lock = compute_fact_lock(before_text, after_text) if (before_text or after_text) else None

    return {
        "before_score": before["ai_risk_score"],
        "after_score": after["ai_risk_score"],
        "delta_score": delta_total,
        "before_over_humanization": before["over_humanization_score"],
        "after_over_humanization": after["over_humanization_score"],
        "before_verdict": before["verdict"],
        "after_verdict": after["verdict"],
        "cv_before": before["rhythm"]["cv"],
        "cv_after": after["rhythm"]["cv"],
        "length_delta_pct": len_delta_pct,
        "dimension_deltas": dim_deltas,
        "fact_lock": fact_lock,
        "term_lock": after.get("term_lock"),
        "before": before,
        "after": after,
    }


def _format_single_report(rep: dict[str, Any]) -> str:
    weights = rep.get("dimension_weights") or get_weights(str(rep.get("preset", "general")))
    lines = [
        f"=== Human-Voice Audit ({rep['language'].upper()} | preset={rep['preset']}) ===",
        f"AI Risk Score       : {rep['ai_risk_score']} / 100  ->  {rep['verdict']}",
        f"Over-Humanization   : {rep['over_humanization_score']} / 100  (<=25 natural, >25 try-hard/greasy)",
        f"Size & Rhythm       : {rep['total_tokens']} tokens | {rep['sentence_count']} sentences | avg={rep['rhythm']['avg_sentence_tokens']} | CV={rep['rhythm']['cv']}",
        "",
        "Dimensions (0=human, 100=heavy AI):",
        f"  - lexical_cliche     ({int(round(weights['lexical_cliche'] * 100)):>2d}%): {rep['dimensions']['lexical_cliche']}",
        f"  - syntax_template    ({int(round(weights['syntax_template'] * 100)):>2d}%): {rep['dimensions']['syntax_template']}",
        f"  - rhythm_uniformity  ({int(round(weights['rhythm_uniformity'] * 100)):>2d}%): {rep['dimensions']['rhythm_uniformity']}",
        f"  - structural_formula ({int(round(weights['structural_formula'] * 100)):>2d}%): {rep['dimensions']['structural_formula']}",
        f"  - abstract_vagueness ({int(round(weights['abstract_vagueness'] * 100)):>2d}%): {rep['dimensions']['abstract_vagueness']}",
        f"  - emotional_flatness ({int(round(weights['emotional_flatness'] * 100)):>2d}%): {rep['dimensions']['emotional_flatness']}",
    ]
    if rep["structure_flags"]:
        lines.append("")
        lines.append("Structure Flags:")
        for fl in rep["structure_flags"]:
            lines.append(f"  * {fl}")
    if rep.get("emotion_flags"):
        lines.append("")
        lines.append("Emotion Flags:")
        for fl in rep["emotion_flags"]:
            lines.append(f"  * {fl}")
    if rep["over_humanization_flags"]:
        lines.append("")
        lines.append("Over-Humanization Flags:")
        for fl in rep["over_humanization_flags"]:
            lines.append(f"  ! {fl}")
    if rep["term_lock"]["enabled"]:
        tl = rep["term_lock"]
        status = "PASS" if tl["passed"] else f"FAIL (missing: {', '.join(tl['missing_terms'])})"
        lines.append("")
        lines.append(f"Term-Lock           : {status}")
    if rep["top_findings"]:
        lines.append("")
        lines.append(f"Top {len(rep['top_findings'])} Hotspots:")
        for f in rep["top_findings"]:
            lines.append(f"  [L{f['line']}] {', '.join(f['issues'])}")
            lines.append(f"      Text: {f['text']}")
            lines.append(f"      Fix : {f['suggestion']}")
    return "\n".join(lines)


def _format_compare_report(cmp_res: dict[str, Any]) -> str:
    b = cmp_res["before"]
    a = cmp_res["after"]
    lines = [
        f"=== Human-Voice Before/After Comparison (preset={a['preset']}) ===",
        f"AI Risk Score     : {b['ai_risk_score']} [{b['verdict']}]  ->  {a['ai_risk_score']} [{a['verdict']}]  (delta: {cmp_res['delta_score']:+.1f})",
        f"Over-Humanization : {b['over_humanization_score']}  ->  {a['over_humanization_score']}",
        f"Sentence CV       : {b['rhythm']['cv']}  ->  {a['rhythm']['cv']}  (tokens: {b['total_tokens']} -> {a['total_tokens']}, {cmp_res['length_delta_pct']:+.1f}%)",
        "",
        "Dimension Breakdown (Before -> After):",
    ]
    for k in WEIGHTS:
        d = cmp_res["dimension_deltas"][k]
        lines.append(f"  - {k:<20}: {b['dimensions'][k]:>5.1f} -> {a['dimensions'][k]:>5.1f}  ({d:+.1f})")

    if cmp_res.get("fact_lock"):
        fl = cmp_res["fact_lock"]
        lines.append("")
        if fl["passed"] and not fl["has_added_numbers"]:
            lines.append("Fact-Lock Guard   : PASS (all numbers/quantities/versions/dates/code preserved)")
        else:
            lines.append("Fact-Lock Guard   : CHECK REQUIRED")
            for cat, vals in fl["missing"].items():
                if vals:
                    lines.append(f"  - Missing {cat}: {', '.join(vals)}")
            for cat, vals in fl["added"].items():
                if vals:
                    lines.append(f"  + Added {cat}  : {', '.join(vals)} (verify no hallucination)")

    if cmp_res.get("term_lock") and cmp_res["term_lock"]["enabled"]:
        tl = cmp_res["term_lock"]
        status = "PASS" if tl["passed"] else f"FAIL (missing: {', '.join(tl['missing_terms'])})"
        lines.append(f"Term-Lock Guard   : {status}")

    if a["top_findings"]:
        lines.append("")
        lines.append("Remaining Hotspots in After:")
        for f in a["top_findings"]:
            lines.append(f"  [L{f['line']}] {', '.join(f['issues'])} | {f['text']}")
    else:
        lines.append("")
        lines.append("Remaining Hotspots in After: None (0 cliché/template hits)")
    return "\n".join(lines)


def _read_input(path_str: str) -> str:
    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {path_str}")
    return p.read_text(encoding="utf-8", errors="replace")


def _parse_lock_terms(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [t.strip() for t in re.split(r"[,，;；]", raw) if t.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Quantified AI-writing diagnostic, over-humanization guard & Fact-Lock.")
    parser.add_argument("input", nargs="?", help="Path to Markdown/text file to audit.")
    parser.add_argument("--text", help="Raw text string to audit directly.")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="Compare two files (before vs after).")
    parser.add_argument("--lang", choices=["auto", "zh", "en"], default="auto", help="Language mode (default: auto).")
    parser.add_argument(
        "--preset",
        choices=["general", "tech", "essay", "workplace", "academic", "social"],
        default="general",
        help="Writing preset context (default: general).",
    )
    parser.add_argument("--lock-terms", help="Comma-separated domain/academic terms that must be preserved verbatim.")
    parser.add_argument("--top", type=int, default=5, help="Max hotspot sentences to show (default: 5).")
    parser.add_argument("--json", action="store_true", help="Output structured JSON.")
    args = parser.parse_args(argv)

    lock_terms = _parse_lock_terms(args.lock_terms)

    if args.compare:
        before_text = _read_input(args.compare[0])
        after_text = _read_input(args.compare[1])
        res = compare_reports(
            analyze_text(before_text, lang=args.lang, preset=args.preset, top_n=args.top, lock_terms=lock_terms),
            analyze_text(after_text, lang=args.lang, preset=args.preset, top_n=args.top, lock_terms=lock_terms),
            before_text=before_text,
            after_text=after_text,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else _format_compare_report(res))
        return 0

    if args.text is not None:
        raw_text = args.text
    elif args.input:
        raw_text = _read_input(args.input)
    elif not sys.stdin.isatty():
        raw_text = sys.stdin.read()
    else:
        parser.error("Provide an input file, --text, --compare BEFORE AFTER, or stdin.")
        return 2

    res = analyze_text(raw_text, lang=args.lang, preset=args.preset, top_n=args.top, lock_terms=lock_terms)
    print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else _format_single_report(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
