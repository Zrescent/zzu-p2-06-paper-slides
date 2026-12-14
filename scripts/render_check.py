#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""render_check.py — render a PPTX to a real PDF and PNG page previews.

Deterministic rendering only: it opens the deck the same way a reviewer would,
so the agent can inspect overflowing text, missing fonts, or figure problems,
then fix the manifest and rebuild. It does not modify the PPTX.

Renderers, in order of preference:
  - LibreOffice  (`soffice --headless --convert-to pdf`) on Linux/macOS
  - Microsoft PowerPoint COM (Windows) as development fallback

The PDF is then rasterised to PNG at `--dpi` (PyMuPDF, falling back to
pdftoppm).

Usage
-----
    python render_check.py <deck.pptx> <out_dir> [--dpi 120]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import pymupdf as fitz  # noqa: F401
except ImportError:  # pragma: no cover
    import fitz  # type: ignore


def find_exe(names):
    for nm in names:
        p = shutil.which(nm)
        if p:
            return p
    return None


def render_soffice(pptx, out_dir):
    soffice = find_exe(["soffice", "libreoffice"])
    if not soffice:
        return None, "soffice not found"
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf",
         "--outdir", str(out_dir), str(pptx)],
        capture_output=True, text=True, timeout=300,
    )
    pdf = out_dir / (Path(pptx).stem + ".pdf")
    if proc.returncode != 0 or not pdf.exists():
        return None, f"soffice failed ({proc.returncode}): {proc.stderr[:800]}"
    return pdf, "libreoffice"


def render_powerpoint_com(pptx, out_dir):
    """Windows-only fallback (PowerPoint COM via powershell.exe).

    Uses a subprocess so no pywin32/comtypes wheel is required."""
    if os.name != "nt":
        return None, "PowerPoint COM needs Windows"
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = out_dir / (Path(pptx).stem + ".pdf")
    ps = r"""
$ErrorActionPreference = 'Stop'
$ppt = New-Object -ComObject PowerPoint.Application
$pres = $ppt.Presentations.Open($env:PPT_PATH, $true, $false, $false)
$pres.SaveAs($env:PDF_PATH, 32)   # 32 = ppSaveAsPDF
$pres.Close()
$ppt.Quit()
"""
    env = os.environ.copy()
    env["PPT_PATH"] = str(Path(pptx).resolve())
    env["PDF_PATH"] = str(pdf.resolve())
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=300, env=env)
    except FileNotFoundError:
        return None, "powershell.exe not found"
    if proc.returncode != 0 or not pdf.exists():
        return None, f"PowerPoint COM failed ({proc.returncode}): {proc.stderr[:800]}"
    return pdf, "powerpoint-com"


def pdf_to_png(pdf, out_dir, dpi):
    page_dir = out_dir / "pages"
    page_dir.mkdir(parents=True, exist_ok=True)
    try:
        doc = fitz.open(str(pdf))
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        paths = []
        for i in range(len(doc)):
            out = page_dir / f"page_{i + 1:03d}.png"
            doc[i].get_pixmap(matrix=mat, alpha=False).save(str(out))
            paths.append(str(out))
        n = len(doc)
        doc.close()
        return paths, n, "pymupdf"
    except Exception:  # noqa: BLE001 - try poppler
        pdftoppm = find_exe(["pdftoppm"])
        if not pdftoppm:
            return [], 0, "no pymupdf and no pdftoppm"
        proc = subprocess.run(
            [pdftoppm, "-png", "-r", str(dpi), str(pdf),
             str(page_dir / "page")], capture_output=True, text=True)
        paths = sorted(str(p) for p in page_dir.glob("page-*.png"))
        return paths, len(paths), "pdftoppm"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render PPTX to PDF/PNG previews.")
    ap.add_argument("pptx", help="Input deck")
    ap.add_argument("out_dir", help="Output directory for preview.pdf and pages/")
    ap.add_argument("--dpi", type=int, default=120, help="PNG render DPI (default 120)")
    args = ap.parse_args(argv)

    pptx = Path(args.pptx)
    out_dir = Path(args.out_dir)
    if not pptx.exists():
        print(f"[render_check] ERROR: PPTX not found: {pptx}", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)

    pdf, renderer = render_soffice(pptx, out_dir)
    if pdf is None:
        pdf, renderer = render_powerpoint_com(pptx, out_dir)

    if pdf is None or not pdf.exists():
        print(f"[render_check] ERROR: cannot render PPTX -> PDF: {renderer}", file=sys.stderr)
        return 3

    pngs, n_pages, rasterizer = pdf_to_png(pdf, out_dir, args.dpi)

    report = {
        "pptx": str(pptx),
        "pdf": str(pdf),
        "renderer": renderer,
        "rasterizer": rasterizer,
        "dpi": args.dpi,
        "rendered_pages": n_pages,
        "png_pages": [str(p) for p in pngs],
    }
    (out_dir / "render_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    ok = n_pages >= 1
    print(f"[render_check] {'OK' if ok else 'WARN'} renderer={renderer} "
          f"pages={n_pages} rasterizer={rasterizer}")
    print(f"[render_check] pdf   -> {pdf}")
    print(f"[render_check] pages -> {out_dir / 'pages'}")
    return 0 if ok else 4


if __name__ == "__main__":
    sys.exit(main())