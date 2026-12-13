#!/usr/bin/env python3
"""
renderer.py — Render .pptx slides to PNG images for pixel-level visual texture
diagnostics.

Preferred pipeline on Windows:
  win32com (PowerPoint COM -> PDF) + PyMuPDF (pymupdf/fitz -> PNG)
Fallback:
  LibreOffice (`soffice --headless --convert-to pdf`) + PyMuPDF

Always cleans up temporary files and COM resources safely; degrades gracefully
without raising when PowerPoint / PyMuPDF / Pillow are unavailable.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any


def _import_pymupdf() -> Any | None:
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except ImportError:
        pass
    try:
        import fitz  # type: ignore

        return fitz
    except ImportError:
        return None


def get_render_capabilities() -> dict[str, Any]:
    """Probe local optional dependencies for PPTX structure & pixel rendering."""
    pptx_ok = importlib.util.find_spec("pptx") is not None
    pillow_ok = importlib.util.find_spec("PIL") is not None
    pymupdf_ok = (
        importlib.util.find_spec("pymupdf") is not None
        or importlib.util.find_spec("fitz") is not None
    )
    win32com_ok = importlib.util.find_spec("win32com") is not None
    soffice_path = shutil.which("soffice") or shutil.which("libreoffice")
    libreoffice_ok = bool(soffice_path)

    preferred: str | None = None
    if win32com_ok and pymupdf_ok and pillow_ok:
        preferred = "powerpoint_com"
    elif libreoffice_ok and pymupdf_ok and pillow_ok:
        preferred = "libreoffice"

    return {
        "pptx_available": pptx_ok,
        "pillow_available": pillow_ok,
        "pymupdf_available": pymupdf_ok,
        "win32com_available": win32com_ok,
        "libreoffice_available": libreoffice_ok,
        "can_render_pixels": preferred is not None,
        "preferred_backend": preferred,
    }


def _export_pdf_via_powerpoint(pptx_path: Path, pdf_path: Path) -> tuple[bool, str]:
    """Export .pptx to .pdf using Windows PowerPoint COM automation safely."""
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except ImportError as exc:
        return False, f"win32com unavailable: {exc}"

    com_inited = False
    app = None
    presentation = None
    had_existing_presentations = False
    try:
        pythoncom.CoInitialize()
        com_inited = True
        app = win32com.client.DispatchEx("PowerPoint.Application")
        try:
            had_existing_presentations = app.Presentations.Count > 0
        except Exception:
            had_existing_presentations = False

        # WithWindow=False avoids flashing UI windows during background export
        presentation = app.Presentations.Open(
            str(pptx_path.resolve()),
            ReadOnly=True,
            Untitled=False,
            WithWindow=False,
        )
        # ppSaveAsPDF == 32
        presentation.SaveAs(str(pdf_path.resolve()), 32)
        return pdf_path.is_file() and pdf_path.stat().st_size > 0, ""
    except Exception as exc:
        return False, f"PowerPoint COM export failed: {exc}"
    finally:
        if presentation is not None:
            try:
                presentation.Close()
            except Exception:
                pass
        if app is not None and not had_existing_presentations:
            try:
                if app.Presentations.Count == 0:
                    app.Quit()
            except Exception:
                try:
                    app.Quit()
                except Exception:
                    pass
        if com_inited:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def _export_pdf_via_libreoffice(pptx_path: Path, pdf_dir: Path) -> tuple[Path | None, str]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None, "LibreOffice soffice not found in PATH."
    try:
        proc = subprocess.run(
            [
                soffice,
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(pdf_dir),
                str(pptx_path.resolve()),
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode != 0:
            return None, f"LibreOffice failed (exit {proc.returncode}): {proc.stderr.strip()[:200]}"
        expected = pdf_dir / f"{pptx_path.stem}.pdf"
        if expected.is_file() and expected.stat().st_size > 0:
            return expected, ""
        return None, "LibreOffice produced no PDF file."
    except Exception as exc:
        return None, f"LibreOffice export error: {exc}"


def render_pdf_to_pngs(
    pdf_path: Path,
    out_dir: Path,
    *,
    dpi: int = 120,
    max_slides: int = 60,
) -> list[dict[str, Any]]:
    """Rasterize pages of a PDF to PNG files via PyMuPDF."""
    pymupdf = _import_pymupdf()
    if pymupdf is None:
        raise RuntimeError("PyMuPDF (pymupdf/fitz) is not installed.")

    out_dir.mkdir(parents=True, exist_ok=True)
    images: list[dict[str, Any]] = []
    scale = max(72, min(dpi, 240)) / 72.0
    matrix = pymupdf.Matrix(scale, scale)

    doc = pymupdf.open(str(pdf_path))
    try:
        count = min(len(doc), max_slides)
        for idx in range(count):
            page = doc.load_page(idx)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img_path = out_dir / f"slide_{idx + 1:03d}.png"
            pix.save(str(img_path))
            images.append(
                {
                    "slide_number": idx + 1,
                    "path": str(img_path),
                    "width": pix.width,
                    "height": pix.height,
                }
            )
    finally:
        doc.close()
    return images


def render_pptx_to_images(
    pptx_path: str | Path,
    out_dir: str | Path,
    *,
    dpi: int = 120,
    max_slides: int = 60,
) -> dict[str, Any]:
    """
    Render a .pptx deck to per-slide PNGs inside `out_dir`.

    Never raises for missing rendering environment; returns a structured result
    with `available=False` and `degraded_reason` on fallback.
    """
    src = Path(pptx_path)
    if not src.is_file():
        return {
            "available": False,
            "backend": None,
            "images": [],
            "degraded_reason": f"PPTX file not found: {src}",
        }

    caps = get_render_capabilities()
    if not caps["pymupdf_available"] or not caps["pillow_available"]:
        missing = []
        if not caps["pymupdf_available"]:
            missing.append("PyMuPDF")
        if not caps["pillow_available"]:
            missing.append("Pillow")
        return {
            "available": False,
            "backend": None,
            "images": [],
            "degraded_reason": f"缺少像素渲染依赖（{', '.join(missing)}），已自动降级为结构规则诊断。",
        }

    if not caps["win32com_available"] and not caps["libreoffice_available"]:
        return {
            "available": False,
            "backend": None,
            "images": [],
            "degraded_reason": "未检测到 PowerPoint COM 或 LibreOffice 渲染引擎，已自动降级为结构规则诊断。",
        }

    dst_dir = Path(out_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    reasons: list[str] = []

    with tempfile.TemporaryDirectory(prefix="hv_ppt_pdf_") as pdf_tmp:
        pdf_tmp_dir = Path(pdf_tmp)
        pdf_file = pdf_tmp_dir / "deck.pdf"
        backend_used: str | None = None

        if caps["win32com_available"]:
            ok, err = _export_pdf_via_powerpoint(src, pdf_file)
            if ok:
                backend_used = "powerpoint_com"
            elif err:
                reasons.append(err)

        if backend_used is None and caps["libreoffice_available"]:
            lo_pdf, err = _export_pdf_via_libreoffice(src, pdf_tmp_dir)
            if lo_pdf is not None:
                pdf_file = lo_pdf
                backend_used = "libreoffice"
            elif err:
                reasons.append(err)

        if backend_used is None or not pdf_file.is_file():
            return {
                "available": False,
                "backend": None,
                "images": [],
                "degraded_reason": "PPT 渲染导出 PDF 失败，已自动降级为结构规则诊断：" + "; ".join(reasons),
            }

        try:
            images = render_pdf_to_pngs(pdf_file, dst_dir, dpi=dpi, max_slides=max_slides)
        except Exception as exc:
            return {
                "available": False,
                "backend": backend_used,
                "images": [],
                "degraded_reason": f"PDF 转 PNG 失败，已自动降级：{exc}",
            }

        return {
            "available": True,
            "backend": backend_used,
            "images": images,
            "degraded_reason": "",
        }
