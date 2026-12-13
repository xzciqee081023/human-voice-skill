#!/usr/bin/env python3
"""
visual_rules.py — Pixel-level visual texture diagnostics for rendered PPTX slide
images using Pillow (no numpy/opencv required).

Evaluates per-slide:
  1. Edge margin crowding (边缘留白)
  2. Contrast / exposure / washed-out grayness (高对比 / 过曝 / 发灰)
  3. Visual clutter / information entropy (视觉杂乱度 / 信息熵)
  4. Alignment jitter from slide shape geometry (对齐抖动)
  5. Image sharpness / blur risk (图片清晰度)

Every finding and strength strictly follows:
  "页码—问题或亮点—视觉依据—可执行优化建议"
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any


def _make_visual_item(
    *,
    slide_number: int,
    total_slides: int,
    kind: str,
    severity: str,
    title: str,
    impact_basis: str,
    actionable_advice: str,
) -> dict[str, Any]:
    slide_label = f"第{slide_number}页" if slide_number > 0 else f"全局(共{total_slides}页)"
    return {
        "slide": slide_label,
        "slide_number": slide_number,
        "kind": kind,
        "category": "visual",
        "severity": severity,
        "title": title,
        "impact_basis": impact_basis,
        "actionable_advice": actionable_advice,
        "source": "pixel_render",
    }


def _percentile_from_hist(hist: list[int], total: int, pct: float) -> int:
    target = total * pct
    acc = 0
    for val, count in enumerate(hist):
        acc += count
        if acc >= target:
            return val
    return 255


def _shannon_entropy_32bins(hist_256: list[int], total: int) -> float:
    if total <= 0:
        return 0.0
    entropy = 0.0
    for b in range(32):
        cnt = sum(hist_256[b * 8 : (b + 1) * 8])
        if cnt > 0:
            p = cnt / float(total)
            entropy -= p * math.log2(p)
    return round(entropy, 3)


def analyze_slide_image(image_path: str | Path) -> dict[str, Any]:
    """Compute lightweight pixel-level visual metrics for a single rendered slide PNG."""
    try:
        from PIL import Image, ImageFilter  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Pillow is required for pixel-level PPT visual analysis.") from exc

    with Image.open(str(image_path)) as raw_im:
        rgb = raw_im.convert("RGB")
        orig_w, orig_h = rgb.size
        # Downscale to ~480px width for fast, consistent metric computation
        target_w = min(480, orig_w)
        target_h = max(1, int(round(orig_h * (target_w / float(max(orig_w, 1))))))
        im = rgb.resize((target_w, target_h), Image.Resampling.BILINEAR)
        gray = im.convert("L")
        w, h = gray.size
        total_px = w * h

        hist = gray.histogram()
        p05 = _percentile_from_hist(hist, total_px, 0.05)
        p50 = _percentile_from_hist(hist, total_px, 0.50)
        p95 = _percentile_from_hist(hist, total_px, 0.95)
        dyn_range = p95 - p05
        mean_luma = round(sum(i * c for i, c in enumerate(hist)) / float(max(total_px, 1)), 1)
        entropy = _shannon_entropy_32bins(hist, total_px)

        # Edge band crowding (outer 4% border compared against dominant canvas background luma)
        px_gray = list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata())
        # Use histogram mode (dominant background luminance) instead of raw corners,
        # so full-bleed/edge-hugging frames don't mask themselves as the background.
        bg_luma = max(range(256), key=lambda i: hist[i])

        margin_x = max(2, int(round(w * 0.04)))
        margin_y = max(2, int(round(h * 0.04)))
        edge_total = 0
        edge_ink = 0
        for y in range(h):
            row_off = y * w
            if y < margin_y or y >= h - margin_y:
                for x in range(w):
                    edge_total += 1
                    if abs(px_gray[row_off + x] - bg_luma) >= 28:
                        edge_ink += 1
            else:
                for x in list(range(margin_x)) + list(range(w - margin_x, w)):
                    edge_total += 1
                    if abs(px_gray[row_off + x] - bg_luma) >= 28:
                        edge_ink += 1
        edge_ink_ratio = round(edge_ink / float(max(edge_total, 1)), 3)

        # Edge map for visual clutter and sharpness
        edges = gray.filter(ImageFilter.FIND_EDGES)
        edge_px = list(edges.get_flattened_data() if hasattr(edges, "get_flattened_data") else edges.getdata())
        strong_edges = sum(1 for v in edge_px if v >= 35)
        edge_density = round(strong_edges / float(max(total_px, 1)), 3)

        # Sharpness indicator: average gradient energy among top 10% edge pixels
        sorted_edges = sorted(edge_px)
        top_slice = sorted_edges[int(total_px * 0.90) :]
        sharpness_score = round(sum(top_slice) / float(max(len(top_slice), 1)), 1)

        return {
            "width": orig_w,
            "height": orig_h,
            "mean_luma": mean_luma,
            "p05_luma": p05,
            "p50_luma": p50,
            "p95_luma": p95,
            "dynamic_range": dyn_range,
            "luma_entropy": entropy,
            "edge_ink_ratio": edge_ink_ratio,
            "edge_density": edge_density,
            "sharpness_score": sharpness_score,
        }


def _detect_alignment_jitter(slide_meta: dict[str, Any]) -> list[tuple[str, str, float]]:
    """Detect slight left-edge misalignment (0.006 .. 0.025 of slide width) among body shapes."""
    shapes = slide_meta.get("shapes") or []
    # Filter to non-full-width content shapes
    cands = [s for s in shapes if s.get("bbox") and s["bbox"][1] >= 0.14 and s["bbox"][3] <= 0.90]
    jitters: list[tuple[str, str, float]] = []
    for i in range(len(cands)):
        for j in range(i + 1, len(cands)):
            l1 = float(cands[i]["bbox"][0])
            l2 = float(cands[j]["bbox"][0])
            diff = abs(l1 - l2)
            if 0.006 <= diff <= 0.024:
                jitters.append((cands[i]["name"], cands[j]["name"], round(diff, 3)))
    return jitters


def evaluate_rendered_slides(
    image_items: list[dict[str, Any]],
    deck: dict[str, Any],
) -> dict[str, Any]:
    """Run pixel-level visual rules across rendered slide images."""
    slides_by_num = {int(s["slide_number"]): s for s in (deck.get("slides") or [])}
    total = int(deck.get("slide_count") or len(image_items))
    per_slide_scale = 1.0 if total <= 5 else (5.0 / float(total)) ** 0.75

    findings: list[dict[str, Any]] = []
    strengths: list[dict[str, Any]] = []
    per_slide_metrics: list[dict[str, Any]] = []
    pixel_score = 90.0

    for item in image_items:
        sn = int(item["slide_number"])
        img_path = item["path"]
        metrics = analyze_slide_image(img_path)
        metrics["slide_number"] = sn
        per_slide_metrics.append(metrics)

        slide_meta = slides_by_num.get(sn, {})
        has_images = int(slide_meta.get("image_count", 0)) > 0
        slide_visual_issues = 0

        # 1. Edge margin crowding (skip cover slide full-bleed backgrounds unless extreme)
        edge_ink = metrics["edge_ink_ratio"]
        if edge_ink > 0.35 and sn > 1:
            slide_visual_issues += 1
            pixel_score -= 6.0 * per_slide_scale
            findings.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    severity="mid",
                    title=f"画面边缘留白不足（外框 4% 区域内容占比 {int(round(edge_ink * 100))}%）",
                    impact_basis=(
                        f"像素扫描显示第{sn}页四周 4% 安全边界内有 {int(round(edge_ink * 100))}% 的非背景前景像素，"
                        "元素贴边过紧，在投影仪裁切或会议屏播放时易显局促。"
                    ),
                    actionable_advice=f"将第{sn}页四周安全边距统一放大至画布宽度的 5% 以上，避免装饰块或文字框顶到边线。",
                )
            )

        # 2. Washed-out / overexposed / low dynamic range
        dyn = metrics["dynamic_range"]
        mean_luma = metrics["mean_luma"]
        p05 = metrics["p05_luma"]
        p95 = metrics["p95_luma"]
        if mean_luma > 243.0 and p05 > 205:
            slide_visual_issues += 1
            pixel_score -= 9.0 * per_slide_scale
            findings.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    severity="high",
                    title=f"画面整体过曝发白（平均亮度 {mean_luma}，5% 最暗像素仅 {p05}）",
                    impact_basis=(
                        f"渲染画面平均亮度达 {mean_luma}/255 且最深前景灰度高达 {p05}，"
                        "明暗反差极弱，在明亮会议室投屏时内容几乎隐形。"
                    ),
                    actionable_advice=f"加深第{sn}页文字与核心图表主色至深炭黑（#1F2937）或深蓝，避免浅灰字配纯白底。",
                )
            )
        elif dyn < 85:
            slide_visual_issues += 1
            pixel_score -= 8.0 * per_slide_scale
            findings.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    severity="mid",
                    title=f"画面发灰、明暗对比层次不足（动态范围仅 {dyn}/255）",
                    impact_basis=(
                        f"第{sn}页 5%~95% 亮度跨度仅 {dyn}（p05={p05}, p95={p95}，健康参考 >= 110），"
                        "整体灰蒙蒙，缺乏视觉焦点与主次落差。"
                    ),
                    actionable_advice=f"提高第{sn}页标题/主数据与背景的亮度差，减少半透明蒙层叠加，确立 1 个高对比强调色。",
                )
            )
        elif mean_luma < 26.0 and p95 < 100:
            slide_visual_issues += 1
            pixel_score -= 7.0 * per_slide_scale
            findings.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    severity="mid",
                    title=f"画面整体过暗沉闷（平均亮度 {mean_luma}，95% 亮部仅 {p95}）",
                    impact_basis=f"渲染画面整体偏暗且缺乏高亮焦点（p95={p95}），在非暗室环境下观众辨识负担重。",
                    actionable_advice=f"将第{sn}页正文与关键数字提亮至纯白（#FFFFFF）或高明度浅色，拉开深底反差。",
                )
            )

        # 3. Visual clutter / information entropy
        edge_density = metrics["edge_density"]
        entropy = metrics["luma_entropy"]
        if edge_density > 0.24 or (entropy > 4.0 and edge_density > 0.17):
            slide_visual_issues += 1
            pixel_score -= 7.0 * per_slide_scale
            findings.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    severity="mid",
                    title=f"画面视觉杂乱度偏高（边缘密度 {int(round(edge_density * 100))}%，亮度熵 {entropy}）",
                    impact_basis=(
                        f"第{sn}页渲染像素强边缘占比达 {int(round(edge_density * 100))}%、信息熵 {entropy}，"
                        "画面高频线条/碎块过多，观众视线难以在 3 秒内锁定核心区块。"
                    ),
                    actionable_advice=f"合并第{sn}页零散边框与装饰线，用留白或浅色底块代替硬边框，减少同屏独立视觉区块数。",
                )
            )

        # 4. Alignment jitter
        jitters = _detect_alignment_jitter(slide_meta)
        if jitters:
            slide_visual_issues += 1
            pixel_score -= 5.0 * per_slide_scale
            a_name, b_name, diff = jitters[0]
            findings.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    severity="low",
                    title=f"检测到版式轻微对齐抖动（左边界偏移 {round(diff * 100, 1)}% 画布宽）",
                    impact_basis=(
                        f"「{a_name}」与「{b_name}」左边界仅差 {round(diff * 100, 1)}%（属于肉眼可见但未对齐的参差抖动），"
                        "会削弱页面的专业精致度。"
                    ),
                    actionable_advice=f"在 PowerPoint 中同时选中第{sn}页两处元素，执行“排列 → 对齐 → 左对齐”消除细微错位。",
                )
            )

        # 5. Image sharpness / blur risk
        sharp = metrics["sharpness_score"]
        if has_images and sharp < 22.0 and dyn >= 40:
            slide_visual_issues += 1
            pixel_score -= 6.0 * per_slide_scale
            findings.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="issue",
                    severity="mid",
                    title=f"配图清晰度偏低，存在发糊/低分辨率放大风险（锐度指标 {sharp}）",
                    impact_basis=(
                        f"第{sn}页包含位图且高分位边缘梯度仅 {sharp}（清晰页面通常 >= 30），"
                        "推测插入了低分辨率截图或过度拉伸压缩图片。"
                    ),
                    actionable_advice=f"替换第{sn}页模糊截图为原尺寸高清图或矢量图表（SVG/原生 PPT 图表）。",
                )
            )

        # Positive pixel strength
        if slide_visual_issues == 0 and dyn >= 115 and edge_ink <= 0.20 and edge_density <= 0.16:
            strengths.append(
                _make_visual_item(
                    slide_number=sn,
                    total_slides=total,
                    kind="strength",
                    severity="positive",
                    title=f"像素级画面质感干净、对比层次分明（动态范围 {dyn}，边缘留白洁净）",
                    impact_basis=(
                        f"真实渲染画面动态范围 {dyn}/255、外框 4% 区域干扰率仅 {int(round(edge_ink * 100))}%、"
                        f"视觉边缘密度 {int(round(edge_density * 100))}%，投屏清晰度与呼吸感俱佳。"
                    ),
                    actionable_advice=f"保留第{sn}页的配色对比度与外边距规范，作为整套 PPT 的视觉定调样板页。",
                )
            )

    return {
        "pixel_visual_score": round(max(0.0, min(100.0, pixel_score)), 1),
        "slides_analyzed": len(per_slide_metrics),
        "findings": findings,
        "strengths": strengths,
        "per_slide_metrics": per_slide_metrics,
    }
