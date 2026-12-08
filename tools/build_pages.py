#!/usr/bin/env python3
"""
build_pages.py — Build static zero-backend GitHub Pages bundle (_site) using the
exact same Python source files (Pyodide single-source-of-truth).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent

PY_SOURCES = [
    "skills/human-voice/scripts/text_utils.py",
    "skills/human-voice/scripts/audit.py",
    "skills/human-voice/scripts/voice_extract.py",
    "tools/__init__.py",
    "tools/inspector_core.py",
    "tools/card_svg.py",
    "tools/auto_fixer.py",
]

BOOTSTRAP_MARKER = "<!-- __HV_STATIC_BOOTSTRAP__ -->"
BOOTSTRAP_SNIPPET = "<script>window.__HV_STATIC_MODE__ = true;</script>"


def build_pages_bundle(out_dir: Path) -> dict[str, object]:
    """Assemble static GitHub Pages files into `out_dir`."""
    out_dir = out_dir.resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Render index.html with static mode flag
    src_html = (TOOLS_DIR / "static" / "index.html").read_text(encoding="utf-8")
    if BOOTSTRAP_MARKER in src_html:
        out_html = src_html.replace(BOOTSTRAP_MARKER, BOOTSTRAP_SNIPPET, 1)
    else:
        out_html = src_html.replace("</head>", f"  {BOOTSTRAP_SNIPPET}\n</head>", 1)
    (out_dir / "index.html").write_text(out_html, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    # 2. Copy single-source Python engine + benchmark markdown files into py/
    py_root = out_dir / "py"
    manifest_files: list[str] = []

    for rel in PY_SOURCES:
        src = REPO_ROOT / rel
        if not src.is_file():
            raise FileNotFoundError(f"Required Python source missing: {src}")
        dst = py_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        manifest_files.append(rel)

    bench_dir = REPO_ROOT / "benchmarks"
    for md_file in sorted(bench_dir.glob("*.md")):
        rel = f"benchmarks/{md_file.name}"
        dst = py_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(md_file, dst)
        manifest_files.append(rel)

    manifest = {"version": "3.0.0", "files": manifest_files}
    (py_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"out_dir": str(out_dir), "file_count": len(manifest_files) + 2, "files": manifest_files}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages bundle for human-voice-skill.")
    parser.add_argument("--out", default="_site", help="Output directory (default: _site).")
    args = parser.parse_args(argv)
    info = build_pages_bundle(Path(args.out))
    print(f"[OK] Built GitHub Pages bundle at {info['out_dir']} ({info['file_count']} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
