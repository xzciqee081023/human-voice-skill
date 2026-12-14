# Contributing to `human-voice`

Thank you for your interest in improving `human-voice`!

## Architectural Guardrails

1. **Zero Third-Party Dependencies for Core & Browser Playground**:
   - Everything under `skills/human-voice/scripts/` and `tools/discourse_audit.py` **must remain pure Python stdlib** (Python 3.10+) so both the CLI and the in-browser Pyodide Playground run identically without `pip install`.
   - Optional heavy dependencies (e.g., `python-pptx`, `Pillow`, `pymupdf`, `pywin32`) must stay strictly isolated inside `tools/ppt_audit/` and use lazy imports.
2. **Zero False Positives on Pure-Human Controls**:
   - Any calibration or detection rule change must preserve **0 false positives** across the human control samples in `benchmarks/`.
3. **Facts & Terms Never Mutated**:
   - Auto-rewrite or prompt generation features must preserve `Fact-Lock` (numbers, versions, dates, units, inline code) and `Term-Lock`.

## Local Development & Verification

Run the full test suite and static bundle check from the repository root:

```bash
python -m unittest discover -s tests -v
python tools/build_pages.py --out _site
```

If you modify `tools/ppt_audit/`, also verify optional local rendering and structure checks pass with and without optional dependencies installed.

## Pull Request Checklist

- Keep changes focused and minimal.
- Add regression unit tests for any new rule, parser fix, or diagnostic feature.
- Ensure `python -m unittest discover -s tests -v` and `python tools/build_pages.py --out _site` pass before opening a PR.
