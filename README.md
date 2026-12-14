# human-voice

**[English](./README.md) | [简体中文](./README_CN.md)**

> **Make AI write like a real human — not like a PR department, a textbook, or a clickbait marketer.**
> A zero-dependency, test-driven AI-writing ESLint, Auto-Loop rewriter, Fact-Lock / Term-Lock verifier, MCP Server & Voice DNA Agent Skill (`SKILL.md` + Python 3.10+ + Browser Playground).

[![Release v3.3.0](https://img.shields.io/badge/Release-v3.3.0_Marketplace-111827?style=flat-square&logo=github)](https://github.com/xzciqee081023/human-voice-skill/releases/tag/v3.3.0)
[![PyPI](https://img.shields.io/pypi/v/human-voice?style=flat-square&logo=pypi&logoColor=white&color=3776ab)](https://pypi.org/project/human-voice/)
[![Live Playground](https://img.shields.io/badge/Playground-Try_Online_(Zero_Install)-2457f5?style=flat-square&logo=googlechrome&logoColor=white)](https://xzciqee081023.github.io/human-voice-skill/)
[![CI](https://github.com/xzciqee081023/human-voice-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/xzciqee081023/human-voice-skill/actions/workflows/ci.yml)
[![Zero Dependency](https://img.shields.io/badge/Python-3.10%2B_Zero_Dependencies-10b981?style=flat-square)](./hv.py)
[![MCP Ready](https://img.shields.io/badge/MCP-Stdio_Server_Ready-7c3aed?style=flat-square)](./tools/mcp_server.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-slate?style=flat-square)](./LICENSE)

Most "de-AI-ify" prompts only hand the model a banned-words list. Swap out *"It is worth noting"* and the LLM simply rotates to *"Undeniably"*. Worse, pushing too hard turns clean prose into cringe influencer hype (*"OMG guys 🔥!"*) or silently drops version numbers, dates, and domain terms.

`human-voice` treats prose polishing like **ESLint + unit tests for writing** — it scores **6 AI dimensions (`0–100`, including Emotion Authenticity & Paragraph Arc)** plus **4 macro discourse health checks** and **PPT visual/narrative audits**, guards against greasy over-humanization, locks your facts & terms in code, and loops until the draft passes every gate.

<p align="center">
  <img src="./docs/assets/workbench-hero.png" alt="Human-Voice Inspector Web Workbench" width="94%" />
</p>

<p align="center">
  <img src="./docs/assets/audit-card-demo.svg" alt="Human-Voice Before/After Scorecard" width="84%" />
</p>

---

## 3-Second Comparison: Same Draft, Three Outcomes

| Version | Snippet | Verdict |
| :--- | :--- | :--- |
| **Raw AI Draft** | *"It is worth noting that migrating from v1.4 to v2.0 in 2025 fundamentally empowers teams to build an end-to-end closed loop..."* | **FAIL (`55.3`)** · Buzzwords & template cadence |
| **Naive "Humanizer" Prompt** | *"OMG devs!! 🔥 You won't believe how wild the new update is—total game changer!!"* | **FAIL (Greasy `100.0`)** · Dropped `v1.4 -> v2.0` & `2025` |
| **`human-voice` Auto-Loop** | *"We moved from `v1.4` to `v2.0` in 2025. Cutting two synchronous hops shaved p99 latency from 420 ms to 110 ms, though rollback scripts still need manual checks."* | **PASS (`5.9`)** · Greasy `0.0` · **Fact/Term-Lock 100%** |

---

## Why `human-voice` vs. Prompt-Only Tools (e.g., `blader/humanizer`)

| Capability | Banned-Word Prompts | `human-voice` v3.3 |
| :--- | :--- | :--- |
| **Zero-Install Online Playground** | Copy-paste prompts manually | [**Self-Hosted Pyodide Workbench**](https://xzciqee081023.github.io/human-voice-skill/) (`--bundle-pyodide`, zero external CDN uploads) + inline **After** comparison |
| **6-Dim Emotion & Stealth Audit** | Misses fluent columnists & fake emotion | Detects performative emotion, forced uplift, paragraph emotion arcs, meta-narration scaffolding & uniform clause CV |
| **Macro Discourse Audit (4-Dim)** | Only looks at isolated sentences | Zero-dependency opening clarity, transition flow, density rhythm & ending echo checks with `[Paragraph/Line]` anchors & keep-strengths |
| **PPT Narrative & Visual Texture Audit** | Text-only | `hv.py ppt [--render]` extracts per-slide layout, tables/groups & union whitespace + optional PowerPoint COM / LibreOffice + PyMuPDF + Pillow pixel checks |
| **Test-Driven Auto-Loop & Simple Prompt** | One-shot rewrite, hope for the best | **Auto-Loop** (`hv.py fix`) keeps Best-of-N + Web UI offers **Simple Prompt (any AI)** / **Pro Prompt** toggle & 1-click send |
| **Anti-Greasy, Fact/Term-Lock & Native Integrations** | Often drops facts or turns hype | `over_humanization_score`, code-level **Fact-Lock / Term-Lock**, `hv.py mcp`, **GitHub Action (`v3.3.0`)** & SVG/PNG cards |

---

## Quick Start (4 Ways to Use)

### 1. Try Online (Zero Install) or Launch Local Desktop Workbench
Open the [**Human-Voice Online Playground**](https://xzciqee081023.github.io/human-voice-skill/), or run locally with `python hv.py serve --lan` (Windows desktop shortcut: [`tools/launch_workbench.cmd`](./tools/launch_workbench.cmd)):
- Sentence-level red/yellow highlighting + **4-dim Discourse Audit** + **Simple / Pro Prompt** switcher with 1-click send to AI chats
- Inline **After-text Side-by-Side Comparison**, **Auto-Loop Fixer** (BYOK: DeepSeek, OpenAI, or local Ollama), and **Tab 5 PPT Visual & Narrative Audit**
- Exportable **SVG / 2x PNG Audit Scorecards** & **Personal Voice DNA** extraction

### 2. Test-Driven CLI (`hv.py`) — Zero Third-Party Dependencies for Text
```bash
# Install from PyPI (zero dependencies for text; add [ppt] for slide visual audit)
pip install human-voice
# Optional: pip install "human-voice[ppt]"

# Audit a file or directory (exit 1 if AI Risk > 25, suitable for CI; includes discourse summary)
python hv.py check benchmarks/zh_stealth_ai_before.md --preset essay --with-fix-prompt

# Audit a .pptx presentation for slide density, narrative arc, and optional pixel texture (--render)
python hv.py ppt deck.pptx --render --report ppt-report.md

# Auto-Loop rewrite until AI Risk <= 25 AND Fact/Term-Lock PASS
export HV_API_BASE="https://api.deepseek.com/v1"
export HV_API_KEY="sk-..."
python hv.py fix draft.md --preset tech --lock-terms "v2.0,p99" --output clean.md

# Compare Before vs After with Fact-Lock & Term-Lock
python hv.py compare before.md after.md --preset academic --lock-terms "Attention,Ablation,F1"

# Generate a shareable dark-mode SVG scorecard
python hv.py card before.md --after after.md --preset essay --output scorecard.svg

# Extract personal Voice DNA (rhythm CV, discourse markers & exemplar sentences)
python hv.py voice sample1.md sample2.md --name "My Voice" --output voice-profile.md
```

### 3. Native MCP Server (`Cursor` / `Claude Desktop` / `Antigravity`)
Add to your MCP config to expose `audit_text`, `compare_rewrite`, `extract_voice_dna`, and `render_audit_card_svg`:
```json
{
  "mcpServers": {
    "human-voice": {
      "command": "python",
      "args": ["/path/to/human-voice-skill/hv.py", "mcp"]
    }
  }
}
```

### 4. GitHub Action Quality Gate for Docs & Blogs
```yaml
name: Human-Voice Quality Gate
on: [pull_request]

jobs:
  prose-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: xzciqee081023/human-voice-skill@v3.3.0
        with:
          paths: "docs/,README.md"
          preset: "tech"
          fail-above: "25"
          comment-pr: "true"
```

---

## Verified Benchmarks (10 Contrast Pairs + 2 Pure-Human Zero-False-Positive Controls)

Measured directly against [`benchmarks/`](./benchmarks) (`PASS`: `AI Risk <= 25` & `Greasy <= 25`):

| Benchmark Sample (`Preset`) | Before (AI / Greasy) | After (AI / Greasy) | Result |
| :--- | :---: | :---: | :---: |
| Chinese Tech Postmortem (`tech`) | **55.3** / 0.0 (FAIL) | **5.9** / 0.0 (PASS) | `-49.4` (0 hotspots) |
| Chinese Deep Essay (`essay`) | **52.4** / 0.0 (FAIL) | **2.4** / 0.0 (PASS) | `-50.0` (0 hotspots) |
| Chinese Workplace Review (`workplace`) | **47.8** / 0.0 (FAIL) | **0.7** / 0.0 (PASS) | `-47.1` (0 hotspots) |
| English Tech Blog (`tech`) | **65.9** / 0.0 (FAIL) | **1.5** / 0.0 (PASS) | `-64.4` (0 hotspots) |
| Chinese Academic Paper (`academic`, 4 locked terms) | **50.4** / 0.0 (FAIL) | **4.2** / 0.0 (PASS) | `-46.2` (`Term-Lock PASS`) |
| Chinese Social Review (`social`, over-humanized) | 11.9 / **100.0** (FAIL) | **4.6** / 0.0 (PASS) | Greasy cleared (0 hotspots) |
| **Gen-2 Stealth Column AI** (`essay`, 6 locked terms) | **46.1** / 0.0 (FAIL) | **9.3** / 0.0 (PASS) | `-36.8` (`Fact/Term-Lock PASS`) |
| **DeepSeek WeChat Essay** (`essay`, 4 locked terms) | **37.1** / 0.0 (WARN) | **2.7** / 0.0 (PASS) | `-34.4` (`Fact/Term-Lock PASS`) |
| **GPT/Claude Em-Dash Tech Post** (`tech`, 4 locked terms) | **55.0** / 0.0 (FAIL) | **3.7** / 0.0 (PASS) | `-51.3` (`Fact/Term-Lock PASS`) |
| **WP:AISIGNS Academic Prose** (`academic`, 4 locked terms) | **55.2** / 0.0 (FAIL) | **2.9** / 0.0 (PASS) | `-52.3` (`Fact/Term-Lock PASS`) |
| **Human Control: Chinese Bookstore Essay** (`essay`) | — | **3.4** / 0.0 (PASS) | **0 false positives** (`CV=0.417`) |
| **Human Control: English Engineering Log** (`essay`) | — | **2.2** / 0.0 (PASS) | **0 false positives** (`CV=0.503`) |

---

## Install as an Agent Skill

Compatible with Antigravity, Codex, Claude Code, and Cursor:

- **Windows (PowerShell)**: `powershell -ExecutionPolicy Bypass -File .\install.ps1 -Target shared`
- **macOS / Linux**: `bash ./install.sh shared`

Targets: `shared` (`~/.agents/skills/human-voice`), `antigravity`, `codex`, `claude`, `cursor`, `all`.

For full methodology, contributing guide, security policy, and roadmap, see [docs/methodology.md](./docs/methodology.md), [CONTRIBUTING.md](./CONTRIBUTING.md), [SECURITY.md](./SECURITY.md), [CHANGELOG.md](./CHANGELOG.md), and [ROADMAP.md](./ROADMAP.md).

## License

[MIT](./LICENSE)
