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
import urllib.request
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent

PYODIDE_VERSION = "0.27.5"
PYODIDE_CORE_FILES = (
    "pyodide.js",
    "pyodide.asm.js",
    "pyodide.asm.wasm",
    "python_stdlib.zip",
    "pyodide-lock.json",
)
PYODIDE_MIRRORS = (
    f"https://fastly.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/",
    f"https://gcore.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/",
    f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/",
)

PY_SOURCES = [
    "skills/human-voice/scripts/text_utils.py",
    "skills/human-voice/scripts/audit.py",
    "skills/human-voice/scripts/voice_extract.py",
    "tools/__init__.py",
    "tools/discourse_audit.py",
    "tools/inspector_core.py",
    "tools/card_svg.py",
    "tools/auto_fixer.py",
]

BOOTSTRAP_MARKER = "<!-- __HV_STATIC_BOOTSTRAP__ -->"
BOOTSTRAP_SNIPPET = "<script>window.__HV_STATIC_MODE__ = true;</script>"


def _ensure_pyodide_cache(cache_dir: Path) -> Path:
    """Download core Pyodide runtime files once into `cache_dir` with multi-mirror fallback."""
    cache_dir = cache_dir.resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)
    for fname in PYODIDE_CORE_FILES:
        dst = cache_dir / fname
        if dst.is_file() and dst.stat().st_size > 0:
            continue
        last_err: Exception | None = None
        for base in PYODIDE_MIRRORS:
            url = base + fname
            tmp = cache_dir / f".{fname}.tmp"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Human-Voice-Builder"})
                with urllib.request.urlopen(req, timeout=60) as resp, tmp.open("wb") as fh:
                    shutil.copyfileobj(resp, fh)
                if not tmp.is_file() or tmp.stat().st_size == 0:
                    raise OSError(f"Downloaded empty file from {url}")
                tmp.replace(dst)
                last_err = None
                break
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if tmp.exists():
                    tmp.unlink()
        if last_err is not None:
            raise RuntimeError(f"Failed to download {fname} from all Pyodide mirrors: {last_err}") from last_err
    return cache_dir


def build_pages_bundle(
    out_dir: Path,
    bundle_pyodide: bool = False,
    pyodide_cache_dir: Path | None = None,
    make_zip: Path | None = None,
) -> dict[str, object]:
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

    pyodide_bundled_count = 0
    if bundle_pyodide:
        cache = pyodide_cache_dir or (REPO_ROOT / ".cache" / "pyodide" / PYODIDE_VERSION)
        cache = _ensure_pyodide_cache(cache)
        pyodide_dir = out_dir / "pyodide"
        pyodide_dir.mkdir(parents=True, exist_ok=True)
        for fname in PYODIDE_CORE_FILES:
            shutil.copy2(cache / fname, pyodide_dir / fname)
            pyodide_bundled_count += 1

    manifest = {
        "version": "3.3.0",
        "pyodide_local": bool(bundle_pyodide),
        "pyodide_version": PYODIDE_VERSION,
        "files": manifest_files,
    }
    (py_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if make_zip is not None:
        zip_path = make_zip.resolve()
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(out_dir.rglob("*")):
                if item.is_file():
                    zf.write(item, item.relative_to(out_dir).as_posix())

    return {
        "out_dir": str(out_dir),
        "file_count": len(manifest_files) + 2 + pyodide_bundled_count,
        "files": manifest_files,
        "pyodide_local": bool(bundle_pyodide),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages bundle for human-voice-skill.")
    parser.add_argument("--out", default="_site", help="Output directory (default: _site).")
    parser.add_argument(
        "--bundle-pyodide",
        action="store_true",
        help="Bundle self-hosted Pyodide core runtime under pyodide/ (zero external CDN needed).",
    )
    parser.add_argument("--pyodide-cache", help="Optional local cache directory for Pyodide core files.")
    parser.add_argument("--zip", help="Optional output .zip archive path for static hosting upload.")
    args = parser.parse_args(argv)
    cache_dir = Path(args.pyodide_cache) if args.pyodide_cache else None
    zip_path = Path(args.zip) if args.zip else None
    info = build_pages_bundle(
        Path(args.out),
        bundle_pyodide=bool(args.bundle_pyodide),
        pyodide_cache_dir=cache_dir,
        make_zip=zip_path,
    )
    extra = " + self-hosted Pyodide" if info["pyodide_local"] else ""
    print(f"[OK] Built static bundle at {info['out_dir']} ({info['file_count']} files{extra})")
    if zip_path is not None:
        print(f"[OK] Created zip archive at {zip_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
