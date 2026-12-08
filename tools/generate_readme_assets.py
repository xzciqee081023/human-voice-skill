#!/usr/bin/env python3
"""
generate_readme_assets.py — Generate real SVG scorecard and live Web Workbench
hero screenshot in docs/assets/ for README.md / README_CN.md.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import threading
import time

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
ASSETS_DIR = REPO_ROOT / "docs" / "assets"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.card_svg import render_compare_card_svg  # noqa: E402
from tools.inspector_core import compare_with_report, load_benchmark  # noqa: E402
from tools.inspector_server import create_server  # noqa: E402

BROWSER_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


def generate_demo_card_svg() -> Path:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    bench = load_benchmark("zh_stealth_ai")
    cmp_res = compare_with_report(
        bench["before"],
        bench["after"],
        preset=bench["preset"],
        lock_terms=bench["lock_terms"],
    )
    svg = render_compare_card_svg(
        cmp_res,
        title="Gen-2 Stealth AI Rewrite (Essay + 6 Locked Terms)",
    )
    out_svg = ASSETS_DIR / "audit-card-demo.svg"
    out_svg.write_text(svg, encoding="utf-8")
    return out_svg


def capture_workbench_screenshot() -> Path | None:
    browser = next((p for p in BROWSER_CANDIDATES if p.is_file()), None)
    if browser is None:
        print("[WARN] Neither Chrome nor Edge found; skipping workbench-hero.png screenshot.")
        return None

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    out_png = ASSETS_DIR / "workbench-hero.png"
    server = create_server("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.3)

    url = f"http://127.0.0.1:{port}/?demo=zh_stealth_ai"
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--window-size=1440,920",
        "--virtual-time-budget=3500",
        f"--screenshot={out_png}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if proc.returncode != 0 or not out_png.is_file():
            print(f"[WARN] Headless screenshot failed (code={proc.returncode}): {proc.stderr[:300]}")
            return None
        return out_png
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def main() -> int:
    svg_path = generate_demo_card_svg()
    print(f"[OK] Generated SVG card -> {svg_path}")
    png_path = capture_workbench_screenshot()
    if png_path:
        print(f"[OK] Captured Web Workbench screenshot -> {png_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
