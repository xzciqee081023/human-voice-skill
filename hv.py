#!/usr/bin/env python3
"""
hv.py — Unified CLI & Web Workbench Launcher for human-voice-skill.

Commands:
  python hv.py check <file_or_dir> [--preset essay] [--fail-above 25] [--report out.md]
  python hv.py compare <before> <after> [--preset essay] [--lock-terms "A,B"]
  python hv.py fix <file> [--preset essay] [--api-base URL] [--model MODEL] [--in-place]
  python hv.py card <file> [--after <after.md>] [--output card.svg]
  python hv.py voice <file1> [file2 ...] [--name "Author"] [--output voice-profile.md]
  python hv.py ppt <deck.pptx> [--render] [--report out.md] [--json]
  python hv.py mcp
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
from tools.auto_fixer import auto_fix_text  # noqa: E402
from tools.card_svg import render_compare_card_svg, render_single_card_svg  # noqa: E402
from tools.discourse_audit import format_discourse_cli_summary  # noqa: E402
from tools.inspector_core import (  # noqa: E402
    compare_with_report,
    extract_voice_dna,
    inspect_with_annotations,
    normalize_lock_terms,
)
from tools.inspector_server import run_server  # noqa: E402
from tools.mcp_server import run_stdio_server  # noqa: E402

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
                "discourse": item["inspection"]["discourse"],
            }
            for item in results
        ]
        print(json.dumps(payload[0] if len(payload) == 1 else payload, ensure_ascii=False, indent=2))
    elif len(results) == 1:
        print(_format_single_report(results[0]["inspection"]["report"]))
        print(format_discourse_cli_summary(results[0]["inspection"]["discourse"]))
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
    host = "0.0.0.0" if args.lan else args.host
    run_server(port=args.port, open_browser=not args.no_browser, host=host)
    return 0


def _cmd_fix(args: argparse.Namespace) -> int:
    src = Path(args.file)
    if not src.is_file():
        raise FileNotFoundError(f"File not found: {src}")
    raw_text = src.read_text(encoding="utf-8", errors="replace")
    res = auto_fix_text(
        raw_text,
        preset=args.preset,
        lang=args.lang,
        lock_terms=args.lock_terms,
        target_score=args.target_score,
        max_rounds=args.max_rounds,
        api_base=args.api_base or "",
        api_key=args.api_key or "",
        model=args.model or "",
    )

    out_target: Path | None = None
    if args.in_place:
        out_target = src
    elif args.output:
        out_target = Path(args.output)

    if out_target is not None:
        out_target.parent.mkdir(parents=True, exist_ok=True)
        out_target.write_text(res["final_text"].rstrip() + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if res["passed"] else "WARN/BEST-EFFORT"
        print(
            f"=== Human-Voice Auto-Fix ({status}) | {res['initial_score']} -> {res['final_score']} "
            f"| best_round={res['best_round']} ==="
        )
        for r in res["rounds"]:
            print(
                f"  Round {r['round']}: AI={r['ai_risk_score']:.1f}, Greasy={r['over_humanization_score']:.1f}, "
                f"FactLock={'PASS' if r['fact_lock_passed'] else 'FAIL'}, "
                f"TermLock={'PASS' if r['term_lock_passed'] else 'FAIL'}"
                + (" [BEST]" if r["accepted_as_best"] else "")
            )
        if out_target is not None:
            print(f"Saved rewritten prose to {out_target}")
        else:
            print("\n--- Rewritten Prose ---\n")
            print(res["final_text"])

    return 0 if res["passed"] else 1


def _cmd_card(args: argparse.Namespace) -> int:
    src = Path(args.file)
    if not src.is_file():
        raise FileNotFoundError(f"File not found: {src}")
    before_text = src.read_text(encoding="utf-8", errors="replace")

    if args.after:
        after_path = Path(args.after)
        if not after_path.is_file():
            raise FileNotFoundError(f"After file not found: {after_path}")
        after_text = after_path.read_text(encoding="utf-8", errors="replace")
        cmp_res = compare_with_report(
            before_text,
            after_text,
            preset=args.preset,
            lang=args.lang,
            lock_terms=args.lock_terms,
        )
        title = args.title or f"{src.stem} -> {after_path.stem}"
        svg = render_compare_card_svg(cmp_res, title=title)
    else:
        insp = inspect_with_annotations(
            before_text,
            preset=args.preset,
            lang=args.lang,
            lock_terms=args.lock_terms,
        )
        title = args.title or src.name
        svg = render_single_card_svg(insp["report"], title=title)

    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(svg, encoding="utf-8")
        print(f"Saved SVG scorecard to {out_p}")
    else:
        print(svg)
    return 0


def _cmd_ppt(args: argparse.Namespace) -> int:
    # Lazy import so zero-dependency text commands never require python-pptx
    from tools.ppt_audit import audit_pptx, format_ppt_cli_summary

    res = audit_pptx(Path(args.file), render_pixels=bool(args.render))
    evaluation = res["evaluation"]

    if args.report:
        out_p = Path(args.report)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(res["report_markdown"] + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(evaluation, ensure_ascii=False, indent=2))
    else:
        print(format_ppt_cli_summary(evaluation))
    return 0


def _cmd_mcp(_args: argparse.Namespace) -> int:
    return run_stdio_server()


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
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--lan", action="store_true", help="Allow access from phones on the same Wi-Fi.")
    p_serve.add_argument("--no-browser", action="store_true")

    p_fix = sub.add_parser("fix", help="Run test-driven Auto-Loop rewrite via an OpenAI-compatible LLM.")
    p_fix.add_argument("file", help="Draft file (.md/.txt) to rewrite.")
    p_fix.add_argument("--preset", choices=PRESET_CHOICES, default="general")
    p_fix.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    p_fix.add_argument("--lock-terms", help="Comma-separated domain/academic terms to enforce.")
    p_fix.add_argument("--target-score", type=float, default=25.0)
    p_fix.add_argument("--max-rounds", type=int, default=3)
    p_fix.add_argument("--api-base", help="OpenAI-compatible base URL (or HV_API_BASE env).")
    p_fix.add_argument("--api-key", help="API key (or HV_API_KEY env; optional for Ollama).")
    p_fix.add_argument("--model", help="Model name (or HV_MODEL env; default deepseek-chat).")
    p_fix.add_argument("--output", help="Write rewritten text to this file.")
    p_fix.add_argument("--in-place", action="store_true", help="Overwrite input file with rewritten text.")
    p_fix.add_argument("--json", action="store_true")

    p_card = sub.add_parser("card", help="Render a shareable SVG audit/comparison scorecard.")
    p_card.add_argument("file", help="Input text file (or Before file when --after is set).")
    p_card.add_argument("--after", help="Optional After file for Before -> After comparison card.")
    p_card.add_argument("--preset", choices=PRESET_CHOICES, default="general")
    p_card.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    p_card.add_argument("--lock-terms")
    p_card.add_argument("--title", help="Custom card title.")
    p_card.add_argument("--output", help="Output .svg path (prints to stdout if omitted).")

    p_ppt = sub.add_parser("ppt", help="Audit a .pptx deck for slide density, narrative arc, and visual/layout issues.")
    p_ppt.add_argument("file", help="Input .pptx presentation file.")
    p_ppt.add_argument("--render", action="store_true", help="Render slides to PNG via PowerPoint/LibreOffice + PyMuPDF for pixel texture diagnostics (gracefully degrades if unavailable).")
    p_ppt.add_argument("--report", help="Optional path to save Markdown report.")
    p_ppt.add_argument("--json", action="store_true")

    sub.add_parser("mcp", help="Run zero-dependency stdio MCP Server (JSON-RPC 2.0).")

    args = parser.parse_args(argv)
    if args.command == "check":
        return _cmd_check(args)
    if args.command == "compare":
        return _cmd_compare(args)
    if args.command == "voice":
        return _cmd_voice(args)
    if args.command == "serve":
        return _cmd_serve(args)
    if args.command == "fix":
        return _cmd_fix(args)
    if args.command == "card":
        return _cmd_card(args)
    if args.command == "ppt":
        return _cmd_ppt(args)
    if args.command == "mcp":
        return _cmd_mcp(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
