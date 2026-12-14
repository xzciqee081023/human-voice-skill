# AGENTS.md — Contributor & Codex Maintainer Guide

This file defines repository conventions, architectural redlines, and verification gates for automated agents (such as OpenAI Codex) and human contributors working on `human-voice-skill`.

## Architecture & Module Boundaries

- **Core Text & Discourse Engine (Zero-Dependency Redline)**:
  - `skills/human-voice/scripts/` (`audit.py`, `text_utils.py`, `voice_extract.py`)
  - `tools/discourse_audit.py`, `tools/inspector_core.py`, `tools/card_svg.py`, `tools/auto_fixer.py`
  - **Rule**: Keep these modules 100% pure Python stdlib (Python 3.10+). Do not add third-party imports; they execute identically in the CLI and the in-browser Pyodide Playground (`tools/build_pages.py`).
- **Optional Heavy Dependencies Isolation**:
  - `tools/ppt_audit/` (`extractor.py`, `structure_rules.py`, `renderer.py`, `visual_rules.py`, `report_builder.py`)
  - **Rule**: Lazy-import `python-pptx`, `Pillow`, `pymupdf` (`fitz`), and `win32com` inside functions only. Never import `tools.ppt_audit` eagerly at CLI/server startup or include it in `tools/build_pages.py` `PY_SOURCES`.

## Required Verification Gates

Run both commands from the repository root after any edit:

```bash
python -m unittest discover -s tests -v
python tools/build_pages.py --out _site
```

## Non-Negotiable Quality & Safety Rules

1. **Zero False Positives on Human Controls**: Every rule or weight adjustment must keep `0` false positives across `benchmarks/human_control_*.md`.
2. **Fact-Lock & Term-Lock Integrity**: Never relax number, unit, date, code-block, or locked-term checks, and never let rejected candidates certify a failing draft.
3. **Security & Privacy**: Never log, print, commit, or persist user API keys or credentials; default server binds to `127.0.0.1`.
4. **Minimal Surgical Changes**: Touch only files relevant to the task and preserve all existing tests and benchmark fixtures.
