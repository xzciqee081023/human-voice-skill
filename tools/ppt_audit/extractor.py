#!/usr/bin/env python3
"""
extractor.py — Extract structured per-slide metadata (titles, body items, notes,
font hierarchy, color contrast, bounding boxes, and layout coverage) from .pptx.

Uses lazy import of `python-pptx` so importing other human-voice modules remains
zero-dependency.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
KPI_NUMBER_RE = re.compile(
    r"^[+\-±~≈<>≤≥]?\s*\d[\d,.]*(?:\s*(?:[%‰万亿千百十kKmMbB+倍元天小时分秒ms次项个家条套页组]|/[A-Za-z\u4e00-\u9fff]+))?\+?$"
)
FOOTER_CUE_RE = re.compile(
    r"(?:第\s*\d+\s*页|\d+\s*/\s*\d+|^\d{1,3}$|来源[:：]|数据来源|注[:：]|备注[:：]|©|copyright|confidential|internal\s+use)",
    re.IGNORECASE,
)

GRID_COLS = 40
GRID_ROWS = 24


def _count_tokens(text: str) -> int:
    return len(TOKEN_RE.findall(text))


def _is_kpi_text(text: str, max_pt: float | None) -> bool:
    """Detect large standalone KPI numbers/metrics (e.g., '98.5%', '+32%', '1,200万')."""
    s = text.strip()
    if not s or len(s) > 18:
        return False
    if KPI_NUMBER_RE.match(s):
        return True
    if max_pt is not None and max_pt >= 30.0 and len(s) <= 12 and any(ch.isdigit() for ch in s):
        return True
    return False


def _is_footer_block(text: str, top: float, bottom: float, height: float) -> bool:
    """Detect bottom-of-slide footers, page numbers, footnotes, or source citations."""
    s = text.strip()
    if not s:
        return False
    if top >= 0.85 and len(s) <= 90:
        return True
    if bottom >= 0.90 and height <= 0.14 and len(s) <= 90 and FOOTER_CUE_RE.search(s):
        return True
    if top >= 0.80 and height <= 0.12 and len(s) <= 25 and FOOTER_CUE_RE.search(s):
        return True
    return False


def _compute_grid_coverage(boxes: list[tuple[float, float, float, float]]) -> float:
    """Compute union coverage ratio using a coarse 40x24 grid so stacked shapes don't double-count."""
    if not boxes:
        return 0.0
    covered: set[tuple[int, int]] = set()
    for left, top, right, bottom in boxes:
        x1 = max(0.0, min(1.0, left))
        y1 = max(0.0, min(1.0, top))
        x2 = max(0.0, min(1.0, right))
        y2 = max(0.0, min(1.0, bottom))
        if x2 <= x1 or y2 <= y1:
            continue
        c_start = max(0, min(GRID_COLS - 1, int(x1 * GRID_COLS)))
        c_end = max(c_start + 1, min(GRID_COLS, int(x2 * GRID_COLS + 0.9999)))
        r_start = max(0, min(GRID_ROWS - 1, int(y1 * GRID_ROWS)))
        r_end = max(r_start + 1, min(GRID_ROWS, int(y2 * GRID_ROWS + 0.9999)))
        for r in range(r_start, r_end):
            for c in range(c_start, c_end):
                covered.add((r, c))
    return round(len(covered) / float(GRID_COLS * GRID_ROWS), 3)


def _group_child_transform(
    group_shape: Any,
    parent_bbox_emu: tuple[float, float, float, float],
) -> tuple[float, float, float, float, float, float]:
    """Return (ch_off_x, ch_off_y, scale_x, scale_y, dst_x, dst_y) for mapping group child EMUs."""
    gx, gy, gw, gh = parent_bbox_emu
    try:
        sp = group_shape._element
        # Find grpSpPr/xfrm
        xfrm = None
        for child in sp:
            if child.tag.endswith("grpSpPr"):
                for sub in child:
                    if sub.tag.endswith("xfrm"):
                        xfrm = sub
                        break
                break
        if xfrm is not None:
            ch_off = None
            ch_ext = None
            for sub in xfrm:
                if sub.tag.endswith("chOff"):
                    ch_off = sub
                elif sub.tag.endswith("chExt"):
                    ch_ext = sub
            if ch_off is not None and ch_ext is not None:
                cx = float(ch_off.get("x", "0"))
                cy = float(ch_off.get("y", "0"))
                cw = float(ch_ext.get("cx", "0"))
                ch = float(ch_ext.get("cy", "0"))
                if cw > 0 and ch > 0:
                    return cx, cy, gw / cw, gh / ch, gx, gy
    except Exception:
        pass
    return 0.0, 0.0, 1.0, 1.0, 0.0, 0.0


def _iter_leaf_shapes(
    shapes: Any,
    slide_w: float,
    slide_h: float,
    mso_group_type: Any,
    transform: tuple[float, float, float, float, float, float] | None = None,
) -> list[tuple[Any, tuple[float, float, float, float]]]:
    """Recursively flatten GROUP shapes into leaf shapes with slide-normalized bboxes."""
    results: list[tuple[Any, tuple[float, float, float, float]]] = []
    for shape in shapes:
        raw_l = float(getattr(shape, "left", 0) or 0)
        raw_t = float(getattr(shape, "top", 0) or 0)
        raw_w = float(getattr(shape, "width", 0) or 0)
        raw_h = float(getattr(shape, "height", 0) or 0)

        if transform is not None:
            ch_x, ch_y, sx, sy, dst_x, dst_y = transform
            abs_l = dst_x + (raw_l - ch_x) * sx
            abs_t = dst_y + (raw_t - ch_y) * sy
            abs_w = raw_w * sx
            abs_h = raw_h * sy
        else:
            abs_l, abs_t, abs_w, abs_h = raw_l, raw_t, raw_w, raw_h

        if getattr(shape, "shape_type", None) == mso_group_type and hasattr(shape, "shapes"):
            sub_tf = _group_child_transform(shape, (abs_l, abs_t, abs_w, abs_h))
            results.extend(_iter_leaf_shapes(shape.shapes, slide_w, slide_h, mso_group_type, sub_tf))
        else:
            left = abs_l / slide_w
            top = abs_t / slide_h
            width = abs_w / slide_w
            height = abs_h / slide_h
            results.append((shape, (left, top, left + width, top + height)))
    return results


def _rgb_to_hex(rgb_obj: Any) -> str | None:
    if rgb_obj is None:
        return None
    try:
        s = str(rgb_obj).strip().lstrip("#")
        if len(s) == 6 and all(c in "0123456789abcdefABCDEF" for c in s):
            return f"#{s.upper()}"
    except Exception:
        return None
    return None


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance for a #RRGGBB color."""
    r, g, b = _hex_to_rgb(hex_color)
    channels: list[float] = []
    for c in (r, g, b):
        srgb = c / 255.0
        channels.append(srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """WCAG 2.1 contrast ratio between two #RRGGBB colors (1.0 .. 21.0)."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return round((hi + 0.05) / (lo + 0.05), 2)


def _extract_fill_hex(fill_obj: Any) -> str | None:
    try:
        # MSO_FILL.SOLID == 1
        if fill_obj is None or fill_obj.type != 1:
            return None
        color = fill_obj.fore_color
        if color is not None and getattr(color, "rgb", None) is not None:
            return _rgb_to_hex(color.rgb)
    except Exception:
        return None
    return None


def _extract_slide_bg_hex(slide: Any) -> str:
    """Best-effort slide background color; defaults to #FFFFFF if inherited/unset."""
    bg_hex = _extract_fill_hex(getattr(slide.background, "fill", None))
    if bg_hex:
        return bg_hex
    try:
        layout_bg = _extract_fill_hex(getattr(slide.slide_layout.background, "fill", None))
        if layout_bg:
            return layout_bg
    except Exception:
        pass
    return "#FFFFFF"


def _extract_notes(slide: Any) -> str:
    try:
        if slide.has_notes_slide and slide.notes_slide and slide.notes_slide.notes_text_frame:
            return slide.notes_slide.notes_text_frame.text.strip()
    except Exception:
        return ""
    return ""


def _rect_intersection_ratio(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """Intersection area divided by the smaller box area (0.0 .. 1.0)."""
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    area_a = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
    area_b = max((b[2] - b[0]) * (b[3] - b[1]), 1e-6)
    return inter / min(area_a, area_b)


def _extract_text_frame_info(
    text_frame: Any,
    effective_bg: str,
    all_fonts: set[str],
    text_colors: set[str],
    low_contrast_pairs: list[dict[str, Any]],
) -> tuple[list[str], list[float], list[tuple[str, list[float]]]]:
    """Extract paragraphs, run font sizes, fonts, and contrast issues from a text_frame."""
    chunks: list[str] = []
    sizes: list[float] = []
    para_details: list[tuple[str, list[float]]] = []
    if text_frame is None:
        return chunks, sizes, para_details

    for p in text_frame.paragraphs:
        p_text = p.text.strip()
        if not p_text:
            continue
        chunks.append(p_text)

        p_size = p.font.size.pt if (p.font and p.font.size) else None
        p_name = p.font.name if (p.font and p.font.name) else None
        p_color = _rgb_to_hex(getattr(p.font.color, "rgb", None)) if (p.font and p.font.color) else None

        run_sizes: list[float] = []
        for r in p.runs:
            if not r.text.strip():
                continue
            r_name = (r.font.name if r.font else None) or p_name
            if r_name:
                all_fonts.add(r_name)
            r_size = (r.font.size.pt if (r.font and r.font.size) else None) or p_size
            if r_size:
                run_sizes.append(round(float(r_size), 1))
            r_color = (
                _rgb_to_hex(getattr(r.font.color, "rgb", None))
                if (r.font and r.font.color)
                else None
            ) or p_color
            if r_color:
                text_colors.add(r_color)
                cr = contrast_ratio(r_color, effective_bg)
                if cr < 3.0:
                    low_contrast_pairs.append(
                        {
                            "fg": r_color,
                            "bg": effective_bg,
                            "ratio": cr,
                            "sample": r.text.strip()[:30],
                        }
                    )

        if not run_sizes and p_size:
            run_sizes.append(round(float(p_size), 1))
        if p_name:
            all_fonts.add(p_name)

        sizes.extend(run_sizes)
        para_details.append((p_text, run_sizes))

    return chunks, sizes, para_details


def extract_deck(pptx_path: str | Path) -> dict[str, Any]:
    """Extract structured per-slide features from a .pptx file."""
    path = Path(pptx_path)
    if not path.is_file():
        raise FileNotFoundError(f"PPTX file not found: {path}")

    try:
        from pptx import Presentation  # type: ignore
        from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "python-pptx is required for PPT auditing. Install it locally (outside Pyodide)."
        ) from exc

    prs = Presentation(str(path))
    slide_w = float(prs.slide_width or 1)
    slide_h = float(prs.slide_height or 1)
    slide_w_in = round(slide_w / 914400.0, 2)
    slide_h_in = round(slide_h / 914400.0, 2)

    slides_data: list[dict[str, Any]] = []

    for idx, slide in enumerate(prs.slides, start=1):
        bg_hex = _extract_slide_bg_hex(slide)
        all_fonts: set[str] = set()
        text_colors: set[str] = set()
        low_contrast_pairs: list[dict[str, Any]] = []

        image_count = 0
        table_count = 0
        chart_count = 0
        shapes_meta: list[dict[str, Any]] = []
        text_blocks: list[dict[str, Any]] = []

        title_shape_id = None
        try:
            if slide.shapes.title is not None:
                title_shape_id = slide.shapes.title.shape_id
        except Exception:
            title_shape_id = None

        leaf_shapes = _iter_leaf_shapes(slide.shapes, slide_w, slide_h, MSO_SHAPE_TYPE.GROUP)

        for shape, (left, top, right, bottom) in leaf_shapes:
            width = max(0.0, right - left)
            height = max(0.0, bottom - top)
            area_ratio = max(0.0, width * height)

            is_pic = getattr(shape, "shape_type", None) == MSO_SHAPE_TYPE.PICTURE
            is_tbl = bool(getattr(shape, "has_table", False))
            is_chart = bool(getattr(shape, "has_chart", False))
            if is_pic:
                image_count += 1
            if is_tbl:
                table_count += 1
            if is_chart:
                chart_count += 1

            shape_fill_hex = _extract_fill_hex(getattr(shape, "fill", None))
            effective_bg = shape_fill_hex or bg_hex

            has_text = bool(getattr(shape, "has_text_frame", False))
            shape_text_chunks: list[str] = []
            is_title_shape = title_shape_id is not None and getattr(shape, "shape_id", None) == title_shape_id

            if has_text and shape.text_frame is not None:
                chunks, sizes, para_details = _extract_text_frame_info(
                    shape.text_frame,
                    effective_bg,
                    all_fonts,
                    text_colors,
                    low_contrast_pairs,
                )
                shape_text_chunks.extend(chunks)
                if chunks:
                    text_blocks.append(
                        {
                            "shape_id": getattr(shape, "shape_id", None),
                            "name": getattr(shape, "name", "shape"),
                            "is_title_placeholder": is_title_shape,
                            "is_table": False,
                            "bbox": (left, top, right, bottom),
                            "height": height,
                            "chunks": chunks,
                            "para_details": para_details,
                            "sizes": sizes,
                            "max_pt": max(sizes) if sizes else None,
                            "min_pt": min(sizes) if sizes else None,
                        }
                    )

            if is_tbl and getattr(shape, "table", None) is not None:
                seen_cells: set[int] = set()
                table_row_chunks: list[str] = []
                table_sizes: list[float] = []
                table_para_details: list[tuple[str, list[float]]] = []
                for row in shape.table.rows:
                    row_texts: list[str] = []
                    row_sizes: list[float] = []
                    for cell in row.cells:
                        tc_id = id(getattr(cell, "_tc", cell))
                        if tc_id in seen_cells:
                            continue
                        seen_cells.add(tc_id)
                        cell_bg = _extract_fill_hex(getattr(cell, "fill", None)) or effective_bg
                        c_chunks, c_sizes, _ = _extract_text_frame_info(
                            getattr(cell, "text_frame", None),
                            cell_bg,
                            all_fonts,
                            text_colors,
                            low_contrast_pairs,
                        )
                        if c_chunks:
                            row_texts.append(" ".join(c_chunks))
                            row_sizes.extend(c_sizes)
                    if row_texts:
                        row_line = " | ".join(row_texts)
                        table_row_chunks.append(row_line)
                        table_sizes.extend(row_sizes)
                        table_para_details.append((row_line, row_sizes))

                if table_row_chunks:
                    shape_text_chunks.extend(table_row_chunks)
                    text_blocks.append(
                        {
                            "shape_id": getattr(shape, "shape_id", None),
                            "name": getattr(shape, "name", "table"),
                            "is_title_placeholder": False,
                            "is_table": True,
                            "bbox": (left, top, right, bottom),
                            "height": height,
                            "chunks": table_row_chunks,
                            "para_details": table_para_details,
                            "sizes": table_sizes,
                            "max_pt": max(table_sizes) if table_sizes else None,
                            "min_pt": min(table_sizes) if table_sizes else None,
                        }
                    )

            # Record substantive visual shapes for layout & overlap checks (ignore full-canvas bg rects)
            has_visible_content = bool(shape_text_chunks) or is_pic or is_tbl or is_chart
            if has_visible_content and area_ratio < 0.96:
                shapes_meta.append(
                    {
                        "name": getattr(shape, "name", "shape"),
                        "kind": "image" if is_pic else ("table" if is_tbl else ("chart" if is_chart else "text")),
                        "bbox": [round(left, 3), round(top, 3), round(right, 3), round(bottom, 3)],
                        "area_ratio": round(area_ratio, 3),
                        "out_of_bounds": left < -0.02 or top < -0.02 or right > 1.02 or bottom > 1.02,
                    }
                )

        # --- Stage 2: Select slide title block cleanly (largest font in header/cover region) ---
        title_block_idx: int | None = None
        for bi, blk in enumerate(text_blocks):
            if blk["is_title_placeholder"] and blk["chunks"]:
                title_block_idx = bi
                break

        if title_block_idx is None:
            top_limit = 0.65 if idx == 1 else 0.30
            candidates: list[tuple[float, float, int]] = []
            for bi, blk in enumerate(text_blocks):
                if blk["is_table"]:
                    continue
                _, b_top, _, b_bottom = blk["bbox"]
                if b_top >= top_limit:
                    continue
                joined = " ".join(blk["chunks"]).strip()
                if not joined or len(joined) > 90:
                    continue
                if _is_footer_block(joined, b_top, b_bottom, blk["height"]):
                    continue
                if _is_kpi_text(joined, blk["max_pt"]):
                    continue
                first_p_text, first_p_sizes = blk["para_details"][0]
                first_p_max = max(first_p_sizes) if first_p_sizes else blk["max_pt"]
                if _is_kpi_text(first_p_text, first_p_max):
                    continue
                score_pt = blk["max_pt"] if blk["max_pt"] is not None else 18.0
                # Prefer larger font size first, then higher position (smaller top)
                candidates.append((score_pt, -b_top, bi))
            if candidates:
                candidates.sort(reverse=True)
                title_block_idx = candidates[0][2]

        title_text = ""
        title_font_sizes: list[float] = []
        body_items: list[str] = []
        body_font_sizes: list[float] = []
        footer_items: list[str] = []
        kpi_items: list[str] = []
        all_sizes: list[float] = []
        max_box_bullets = 0
        text_box_count = 0

        if title_block_idx is not None:
            tblk = text_blocks[title_block_idx]
            title_text = " ".join(tblk["chunks"]).strip()
            title_font_sizes.extend(tblk["sizes"])
            all_sizes.extend(tblk["sizes"])

        title_pt_ref = max(title_font_sizes) if title_font_sizes else None

        for bi, blk in enumerate(text_blocks):
            if bi == title_block_idx:
                continue
            all_sizes.extend(blk["sizes"])
            _, b_top, _, b_bottom = blk["bbox"]
            joined = " ".join(blk["chunks"]).strip()

            # 1) Footer / footnote / page number at bottom of slide
            if not blk["is_table"] and _is_footer_block(joined, b_top, b_bottom, blk["height"]):
                footer_items.extend(blk["chunks"])
                continue

            # 2) Top small corner badge / section kicker (not main title, small height at very top)
            is_top_badge = (
                not blk["is_table"]
                and b_top < 0.14
                and blk["height"] <= 0.10
                and len(joined) <= 24
                and (title_pt_ref is None or (blk["max_pt"] is not None and blk["max_pt"] <= title_pt_ref - 6.0))
            )
            if is_top_badge:
                footer_items.extend(blk["chunks"])
                continue

            # 3) Regular body / table / KPI callouts
            box_body_count = 0
            for p_text, p_sizes in blk["para_details"]:
                p_max = max(p_sizes) if p_sizes else None
                if not blk["is_table"] and _is_kpi_text(p_text, p_max):
                    kpi_items.append(p_text)
                    # Count KPI text in total body tokens if desired, but never pollute body_font_max_pt
                    continue
                body_items.append(p_text)
                box_body_count += 1
                # Exclude cover-page decorative/large subtitle or table tiny captions?
                # Keep real body font sizes for hierarchy & readability checks
                body_font_sizes.extend(p_sizes)

            if box_body_count > 0 and not blk["is_table"]:
                text_box_count += 1
                max_box_bullets = max(max_box_bullets, box_body_count)

        # Pairwise overlap detection among substantive shapes
        overlaps: list[dict[str, Any]] = []
        for i in range(len(shapes_meta)):
            for j in range(i + 1, len(shapes_meta)):
                a = tuple(shapes_meta[i]["bbox"])
                b = tuple(shapes_meta[j]["bbox"])
                ratio = _rect_intersection_ratio(a, b)
                if ratio >= 0.15:
                    overlaps.append(
                        {
                            "shape_a": shapes_meta[i]["name"],
                            "shape_b": shapes_meta[j]["name"],
                            "kind_a": shapes_meta[i]["kind"],
                            "kind_b": shapes_meta[j]["kind"],
                            "overlap_ratio": round(ratio, 2),
                        }
                    )

        # Real union canvas coverage via coarse grid (prevents stacked shapes inflating coverage)
        coverage_ratio = _compute_grid_coverage([tuple(s["bbox"]) for s in shapes_meta])
        notes = _extract_notes(slide)
        all_body_text = "\n".join(body_items + kpi_items)
        body_tokens = _count_tokens(all_body_text)
        title_tokens = _count_tokens(title_text)

        slides_data.append(
            {
                "slide_number": idx,
                "title": title_text,
                "title_tokens": title_tokens,
                "body_items": body_items,
                "footer_items": footer_items,
                "kpi_items": kpi_items,
                "bullet_count": len(body_items),
                "max_box_bullets": max_box_bullets,
                "text_box_count": text_box_count,
                "body_tokens": body_tokens,
                "total_tokens": title_tokens + body_tokens,
                "notes": notes,
                "notes_tokens": _count_tokens(notes),
                "fonts": sorted(all_fonts),
                "title_font_pt": max(title_font_sizes) if title_font_sizes else None,
                "body_font_min_pt": min(body_font_sizes) if body_font_sizes else None,
                "body_font_max_pt": max(body_font_sizes) if body_font_sizes else None,
                "font_sizes_pt": sorted(set(all_sizes)),
                "background_hex": bg_hex,
                "text_colors_hex": sorted(text_colors),
                "low_contrast_pairs": low_contrast_pairs,
                "image_count": image_count,
                "table_count": table_count,
                "chart_count": chart_count,
                "shape_count": len(shapes_meta),
                "coverage_ratio": coverage_ratio,
                "whitespace_ratio": round(max(0.0, 1.0 - coverage_ratio), 3),
                "out_of_bounds_shapes": [s["name"] for s in shapes_meta if s["out_of_bounds"]],
                "overlaps": overlaps,
                "shapes": shapes_meta,
            }
        )

    return {
        "file": str(path),
        "slide_count": len(slides_data),
        "slide_width_in": slide_w_in,
        "slide_height_in": slide_h_in,
        "slides": slides_data,
    }
