#!/usr/bin/env python3
"""
hv.py — Unified CLI & Web Workbench Launcher for human-voice-skill.

Commands:
  python hv.py check <file_or_dir> [--preset essay] [--fail-above 25] [--report out.md]
  python hv.py compare <before> <after> [--preset essay] [--lock-terms "A,B"]
  python hv.py voice <file1> [file2 ...] [--name "Author"] [--output voice-profile.md]
  python hv.py serve [--port 8765] [--no-browser]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "human-voice" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from audit import _format_compare_report, _format_single_report  # noqa: E402
from tools.inspector_core import (  # noqa: E402
    compare_with_report,
    extract_voice_dna,
    inspect_with_annotations,
    normalize_lock_terms,
)
from tools.inspector_server import run_server  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

IGNORED_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"}
PRESET_CHOICES = ["general", "tech", "essay", "workplace", "academic", "social"]


def _collect_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if not target.is_dir():
        raise FileNotFoundError(f"Path not found: {target}")
    files: list[Path] = []
    for item in sorted(target.rglob("*")):
        if any(part in IGNORED_DIRS for part in item.parts):
            continue
        if item.is_file() and item.suffix.lower() in (".md", ".txt"):
            files.append(item)
    return files


def _cmd_check(args: argparse.Namespace) -> int:
    target = Path(args.target)
    files = _collect_files(target)
    if not files:
        print(f"No .md/.txt files found under {target}", file=sys.stderr)
        return 2

    lock_terms = normalize_lock_terms(args.lock_terms)
    results: list[dict[str, Any]] = []
    failed_any = False

    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        res = inspect_with_annotations(text, preset=args.preset, lang=args.lang, lock_terms=lock_terms)
        rep = res["report"]
        passed = (
            rep["ai_risk_score"] <= args.fail_above
            and rep["over_humanization_score"] <= 25.0
            and rep["term_lock"]["passed"]
        )
        if not passed:
            failed_any = True
        results.append({"file": str(f), "passed": passed, "inspection": res})

    if args.report:
        report_parts = [f"<!-- File: {item['file']} -->\n{item['inspection']['report_markdown']}" for item in results]
        out_p = Path(args.report)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text("\n\n---\n\n".join(report_parts) + "\n", encoding="utf-8")

    if args.json:
        payload = [
            {
                "file": item["file"],
                "passed": item["passed"],
                "report": item["inspection"]["report"],
            }
            for item in results
        ]
        print(json.dumps(payload[0] if len(payload) == 1 else payload, ensure_ascii=False, indent=2))
    elif len(results) == 1:
        print(_format_single_report(results[0]["inspection"]["report"]))
        if args.with_fix_prompt:
            print("\n" + results[0]["inspection"]["fix_prompt"])
    else:
        print(f"=== Human-Voice Batch Check ({len(results)} files | threshold <= {args.fail_above}) ===")
        for item in results:
            rep = item["inspection"]["report"]
            tag = "PASS" if item["passed"] else "FAIL"
            print(
                f"[{tag}] {item['file']} -> AI={rep['ai_risk_score']:.1f}, "
                f"Greasy={rep['over_humanization_score']:.1f}, CV={rep['rhythm']['cv']}"
            )

    return 1 if failed_any else 0


def _cmd_compare(args: argparse.Namespace) -> int:
    b_path = Path(args.before)
    a_path = Path(args.after)
    if not b_path.is_file():
        raise FileNotFoundError(f"Before file not found: {b_path}")
    if not a_path.is_file():
        raise FileNotFoundError(f"After file not found: {a_path}")
    res = compare_with_report(
        b_path.read_text(encoding="utf-8", errors="replace"),
        a_path.read_text(encoding="utf-8", errors="replace"),
        preset=args.preset,
        lang=args.lang,
        lock_terms=args.lock_terms,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else _format_compare_report(res))
    return 0


def _cmd_voice(args: argparse.Namespace) -> int:
    texts: list[str] = []
    for f in args.files:
        p = Path(f)
        if not p.is_file():
            raise FileNotFoundError(f"Sample file not found: {f}")
        texts.append(p.read_text(encoding="utf-8", errors="replace"))
    res = extract_voice_dna(texts, name=args.name)
    out_txt = json.dumps(res["profile"], ensure_ascii=False, indent=2) if args.json else res["markdown"]
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(out_txt + "\n", encoding="utf-8")
        print(f"Saved voice profile to {out_p}")
    else:
        print(out_txt)
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    run_server(port=args.port, open_browser=not args.no_browser)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Human-Voice unified CLI & local Web workbench.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Inspect a file or directory for AI tone & greasy over-humanization.")
    p_check.add_argument("target", help="File or directory (.md/.txt) to inspect.")
    p_check.add_argument("--preset", choices=PRESET_CHOICES, default="general")
    p_check.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    p_check.add_argument("--lock-terms", help="Comma-separated domain/academic terms to enforce.")
    p_check.add_argument("--fail-above", type=float, default=25.0, help="Exit 1 if score exceeds threshold (default: 25).")
    p_check.add_argument("--report", help="Optional path to save Markdown report.")
    p_check.add_argument("--with-fix-prompt", action="store_true", help="Also print the generated Fix Prompt.")
    p_check.add_argument("--json", action="store_true")

    p_cmp = sub.add_parser("compare", help="Compare Before vs After with Fact-Lock and Term-Lock.")
    p_cmp.add_argument("before")
    p_cmp.add_argument("after")
    p_cmp.add_argument("--preset", choices=PRESET_CHOICES, default="general")
    p_cmp.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    p_cmp.add_argument("--lock-terms")
    p_cmp.add_argument("--json", action="store_true")

    p_voice = sub.add_parser("voice", help="Extract personal Voice DNA from sample files.")
    p_voice.add_argument("files", nargs="+")
    p_voice.add_argument("--name", default="Author Voice")
    p_voice.add_argument("--output")
    p_voice.add_argument("--json", action="store_true")

    p_serve = sub.add_parser("serve", help="Launch the local Human-Voice Inspector Web Workbench.")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--no-browser", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "check":
        return _cmd_check(args)
    if args.command == "compare":
        return _cmd_compare(args)
    if args.command == "voice":
        return _cmd_voice(args)
    if args.command == "serve":
        return _cmd_serve(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
