#!/usr/bin/env python3
"""
tools.ppt_audit — Local optional PPTX item extraction, narrative arc, and visual
texture diagnostics (strictly isolated from zero-dependency Pyodide audit.py).
"""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import Any

from tools.ppt_audit.extractor import extract_deck
from tools.ppt_audit.renderer import get_render_capabilities, render_pptx_to_images
from tools.ppt_audit.report_builder import format_ppt_cli_summary, render_ppt_markdown_report
from tools.ppt_audit.structure_rules import evaluate_deck
from tools.ppt_audit.visual_rules import analyze_slide_image, evaluate_rendered_slides


def audit_pptx(
    pptx_path: str | Path,
    *,
    render_pixels: bool = False,
    dpi: int = 120,
) -> dict[str, Any]:
    """Extract slide items from a .pptx deck and run content/narrative/visual rules.

    When `render_pixels=True`, attempts PowerPoint COM / LibreOffice -> PDF -> PNG
    rendering and runs Pillow pixel-level visual diagnostics, degrading gracefully
    without raising if the local rendering toolchain is unavailable.
    """
    deck = extract_deck(pptx_path)
    evaluation = evaluate_deck(deck)

    render_info: dict[str, Any] = {
        "requested": bool(render_pixels),
        "used": False,
        "backend": None,
        "degraded_reason": "",
        "slides_rendered": 0,
    }
    pixel_metrics: list[dict[str, Any]] = []

    if render_pixels and deck.get("slide_count", 0) > 0:
        with tempfile.TemporaryDirectory(prefix="hv_ppt_render_") as tmp_dir:
            render_res = render_pptx_to_images(pptx_path, tmp_dir, dpi=dpi)
            if render_res.get("available") and render_res.get("images"):
                pixel_eval = evaluate_rendered_slides(render_res["images"], deck)
                render_info["used"] = True
                render_info["backend"] = render_res.get("backend")
                render_info["slides_rendered"] = pixel_eval["slides_analyzed"]
                pixel_metrics = pixel_eval["per_slide_metrics"]

                # Merge findings & strengths and blend visual_texture score
                evaluation["findings"].extend(pixel_eval["findings"])
                sev_rank = {"high": 0, "mid": 1, "low": 2}
                evaluation["findings"].sort(
                    key=lambda x: (sev_rank.get(x["severity"], 3), x["slide_number"])
                )
                evaluation["strengths"].extend(pixel_eval["strengths"])

                dims = evaluation["dimensions"]
                struct_vis = float(dims.get("visual_texture", 85.0))
                pixel_vis = float(pixel_eval["pixel_visual_score"])
                dims["visual_texture"] = round(struct_vis * 0.65 + pixel_vis * 0.35, 1)
                dims["pixel_texture"] = pixel_vis
                overall = round(
                    dims["content_clarity"] * 0.35
                    + dims["narrative_arc"] * 0.30
                    + dims["visual_texture"] * 0.35,
                    1,
                )
                evaluation["overall_score"] = overall
                if overall >= 80.0 and not any(f["severity"] == "high" for f in evaluation["findings"]):
                    evaluation["verdict"] = "READY_TO_PRESENT"
                elif overall >= 60.0:
                    evaluation["verdict"] = "NEEDS_POLISH"
                else:
                    evaluation["verdict"] = "NEEDS_REDESIGN"
            else:
                render_info["degraded_reason"] = str(render_res.get("degraded_reason") or "渲染环境不可用，已降级。")

    evaluation["render_info"] = render_info
    evaluation["pixel_metrics"] = pixel_metrics

    markdown = render_ppt_markdown_report(evaluation)
    return {
        "deck": deck,
        "evaluation": evaluation,
        "report_markdown": markdown,
    }


__all__ = [
    "audit_pptx",
    "extract_deck",
    "evaluate_deck",
    "get_render_capabilities",
    "render_pptx_to_images",
    "analyze_slide_image",
    "evaluate_rendered_slides",
    "render_ppt_markdown_report",
    "format_ppt_cli_summary",
]
