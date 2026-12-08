#!/usr/bin/env python3
"""
ci_check.py — CI & GitHub Action runner for human-voice-skill.

Scans specified files/directories for .md/.txt prose, enforces AI Risk / Greasy /
Term-Lock gates, writes GitHub Actions Step Summary & Outputs, and optionally
emits a shields.io badge JSON and idempotent PR comment Markdown.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.inspector_core import inspect_with_annotations, normalize_lock_terms  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

IGNORED_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules", "_site", "exports"}
PR_COMMENT_MARKER = "<!-- human-voice-gate -->"


def _split_paths(raw_paths: str) -> list[Path]:
    parts = [p.strip() for p in re.split(r"[\n,;]+", raw_paths or "") if p.strip()]
    return [Path(p) for p in parts] if parts else [Path(".")]


def collect_target_files(raw_paths: str) -> list[Path]:
    seen: set[Path] = set()
    files: list[Path] = []
    for target in _split_paths(raw_paths):
        if target.is_file():
            resolved = target.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(target)
        elif target.is_dir():
            for item in sorted(target.rglob("*")):
                if any(part in IGNORED_DIRS for part in item.parts):
                    continue
                if item.is_file() and item.suffix.lower() in (".md", ".txt"):
                    resolved = item.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        files.append(item)
    return files


def _build_summary_markdown(
    results: list[dict[str, Any]],
    *,
    preset: str,
    fail_above: float,
    passed_all: bool,
    avg_score: float,
    max_score: float,
) -> str:
    status_badge = "PASS" if passed_all else "FAIL"
    lines = [
        PR_COMMENT_MARKER,
        f"## Human-Voice Quality Gate — **{status_badge}**",
        "",
        f"- **Checked files**: `{len(results)}` | **Preset**: `{preset}` | **Threshold**: `<= {fail_above}`",
        f"- **Avg AI Risk**: `{avg_score:.1f}` | **Max AI Risk**: `{max_score:.1f}`",
        "",
        "| File | AI Risk | Greasy | Rhythm CV | Term-Lock | Status |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for item in results:
        rep = item["report"]
        tl = rep["term_lock"]
        tl_str = "OFF" if not tl["enabled"] else ("PASS" if tl["passed"] else "FAIL")
        tag = "PASS" if item["passed"] else "FAIL"
        lines.append(
            f"| `{item['file']}` | **{rep['ai_risk_score']:.1f}** | {rep['over_humanization_score']:.1f} | "
            f"{rep['rhythm']['cv']} | {tl_str} | {tag} |"
        )
    if not results:
        lines.append("| *(no .md/.txt files matched)* | - | - | - | - | PASS |")
    return "\n".join(lines) + "\n"


def _write_github_env(
    *,
    passed_all: bool,
    avg_score: float,
    max_score: float,
    checked_files: int,
    summary_md: str,
) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"passed={'true' if passed_all else 'false'}\n")
            fh.write(f"avg_score={avg_score:.1f}\n")
            fh.write(f"max_score={max_score:.1f}\n")
            fh.write(f"checked_files={checked_files}\n")

    gh_sum = os.environ.get("GITHUB_STEP_SUMMARY")
    if gh_sum:
        with open(gh_sum, "a", encoding="utf-8") as fh:
            fh.write(summary_md + "\n")


def run_ci_check(
    *,
    paths: str = ".",
    preset: str = "general",
    lang: str = "auto",
    fail_above: float = 25.0,
    lock_terms: str = "",
    report_path: str = "",
    badge_json_path: str = "",
    comment_out_path: str = "",
) -> tuple[int, dict[str, Any]]:
    files = collect_target_files(paths)
    terms = normalize_lock_terms(lock_terms)
    results: list[dict[str, Any]] = []
    report_blocks: list[str] = []
    passed_all = True

    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        insp = inspect_with_annotations(text, preset=preset, lang=lang, lock_terms=terms)
        rep = insp["report"]
        ok = (
            float(rep["ai_risk_score"]) <= fail_above
            and float(rep["over_humanization_score"]) <= 25.0
            and bool(rep["term_lock"]["passed"])
        )
        if not ok:
            passed_all = False
        results.append({"file": f.as_posix(), "passed": ok, "report": rep})
        report_blocks.append(f"<!-- File: {f.as_posix()} -->\n{insp['report_markdown']}")

    scores = [float(item["report"]["ai_risk_score"]) for item in results]
    avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0
    max_score = round(max(scores), 1) if scores else 0.0

    summary_md = _build_summary_markdown(
        results,
        preset=preset,
        fail_above=fail_above,
        passed_all=passed_all,
        avg_score=avg_score,
        max_score=max_score,
    )

    if report_path:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text("\n\n---\n\n".join(report_blocks) + "\n", encoding="utf-8")

    if badge_json_path:
        bp = Path(badge_json_path)
        bp.parent.mkdir(parents=True, exist_ok=True)
        badge_payload = {
            "schemaVersion": 1,
            "label": "human-voice",
            "message": f"{'PASS' if passed_all else 'FAIL'} avg {avg_score:.1f}",
            "color": "brightgreen" if passed_all else "red",
        }
        bp.write_text(json.dumps(badge_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if comment_out_path:
        cp = Path(comment_out_path)
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(summary_md, encoding="utf-8")

    _write_github_env(
        passed_all=passed_all,
        avg_score=avg_score,
        max_score=max_score,
        checked_files=len(results),
        summary_md=summary_md,
    )

    print(f"=== Human-Voice CI Gate ({len(results)} files | threshold <= {fail_above}) ===")
    for item in results:
        rep = item["report"]
        tag = "PASS" if item["passed"] else "FAIL"
        print(
            f"[{tag}] {item['file']} -> AI={rep['ai_risk_score']:.1f}, "
            f"Greasy={rep['over_humanization_score']:.1f}, CV={rep['rhythm']['cv']}"
        )
    if not results:
        print("No .md/.txt files found for configured paths.")

    payload = {
        "passed": passed_all,
        "checked_files": len(results),
        "avg_score": avg_score,
        "max_score": max_score,
        "results": results,
        "summary_markdown": summary_md,
    }
    return (0 if passed_all else 1), payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CI & GitHub Action gate for human-voice-skill.")
    parser.add_argument("--paths", default=os.environ.get("HV_PATHS", "."), help="Comma/newline separated paths.")
    parser.add_argument("--preset", default=os.environ.get("HV_PRESET", "general"))
    parser.add_argument("--lang", default=os.environ.get("HV_LANG", "auto"))
    parser.add_argument("--fail-above", type=float, default=float(os.environ.get("HV_FAIL_ABOVE", "25")))
    parser.add_argument("--lock-terms", default=os.environ.get("HV_LOCK_TERMS", ""))
    parser.add_argument("--report", default=os.environ.get("HV_REPORT", ""))
    parser.add_argument("--badge-json", default=os.environ.get("HV_BADGE_JSON", ""))
    parser.add_argument("--comment-out", default=os.environ.get("HV_COMMENT_OUT", ""))
    args = parser.parse_args(argv)

    code, _ = run_ci_check(
        paths=args.paths,
        preset=args.preset,
        lang=args.lang,
        fail_above=args.fail_above,
        lock_terms=args.lock_terms,
        report_path=args.report,
        badge_json_path=args.badge_json,
        comment_out_path=args.comment_out,
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
