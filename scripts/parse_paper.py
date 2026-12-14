#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""parse_paper.py — extract structured, traceable text/layout from a research PDF.

Purpose
-------
Turn a paper PDF into the evidence layer used by every later step:
  - page-by-page plain text with stable page markers (paper_text.txt)
  - per-page text/blocks/image layout (extraction.json)
  - rasterised page images for figure/section/caption checking (pages/page_XXX.png)
  - embedded figure images (figures/img_PG_IDX.png)

The stable anchors are PAGE numbers plus paragraph/figure labels. Nothing here
interprets science; it only provides the source-referenced material that the
agent then judges.

Usage
-----
    python parse_paper.py <paper.pdf> <out_dir> [--dpi 150]

Returns exit code 0 on success, non-zero on failure so callers can stop early.

Dependencies
------------
Primary: PyMuPDF (pip install pymupdf). Fallback: poppler pdftotext/pdftoppm.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

try:  # new import name first; old fitz kept as alias fallback
    import pymupdf as fitz  # noqa: F401
except ImportError:  # pragma: no cover - old environment
    import fitz  # type: ignore

# ----------------------------------------------------------------------------
# Section / caption / reference patterns (English + Chinese). These are
# deliberately conservative: they only label lines the agent will still verify.
# ----------------------------------------------------------------------------
SECTION_RE = re.compile(
    r"^\s*(abstract|introduction|background|related\s+work|"
    r"materials?\s+and\s+methods?|methods?|experiments?|results?\s+and\s+"
    r"discussion|results?|discussion|conclusions?|limitations?|"
    r"acknowledg?e?ments?|references|supplementary|"
    r"摘要|引言|前言|背景|相关工作|方法|材料与方法|实验|结果|结果与讨论|讨论|"
    r"结论|局限|局限性|致谢|参考文献|附录)\s*:?\s*$",
    re.IGNORECASE,
)

# Caption line, e.g. "Fig. 3. ...", "Figure 4: ...", "图3 ..."
CAPTION_RE = re.compile(
    r"^\s*(fig(?:ure)?\.?\s*(\d+)[a-zA-Z]?|图\s*(\d+))\s*[.:：、\-]\s*(.+)$",
    re.IGNORECASE,
)

# Inline reference to a figure, e.g. "as shown in Fig. 3", "见图2"
INLINE_FIG_RE = re.compile(r"\b(?:fig(?:ure)?\.?\s*\d+[a-zA-Z]?|图\s*\d+)", re.IGNORECASE)


def norm_fig_label(label: str) -> str:
    """Normalise a raw figure mention to a canonical token like 'Fig3'."""
    m = re.search(r"\d+", label)
    if not m:
        return label.strip()
    return f"Fig{m.group(0)}"


def load_pdf(path: str):
    try:
        doc = fitz.open(path)
        if doc.is_encrypted:
            ok = doc.authenticate("")
            if not ok:
                raise RuntimeError("PDF is encrypted and could not be opened")
        return doc
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Cannot open PDF {path}: {exc}") from exc


def extract_with_pymupdf(pdf: str, out_dir: Path, dpi: int, doc):
    page_dir = out_dir / "pages"
    fig_dir = out_dir / "figures"
    page_dir.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)

    pages = []
    captions = []
    inline_refs = []
    sections = []
    text_lines = []

    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)

    for pno in range(len(doc)):
        page = doc[pno]
        raw_text = page.get_text("text") or ""
        blocks = []
        for b in page.get_text("blocks"):
            x0, y0, x1, y1, btxt, bno, btype = b[0], b[1], b[2], b[3], b[4], b[5], b[6]
            blocks.append({
                "bbox": [round(float(x0), 1), round(float(y0), 1),
                         round(float(x1), 1), round(float(y1), 1)],
                "type": int(btype),
                "text": (btxt or "").strip(),
            })

        # images embedded on this page
        images = []
        try:
            ilist = page.get_images(full=True)
        except Exception:  # noqa: BLE001
            ilist = []
        for i, img in enumerate(ilist):
            xref = img[0]
            name = f"img_{pno + 1:03d}_{i + 1:03d}.png"
            out_path = fig_dir / name
            saved = False
            try:
                pix = fitz.Pixmap(doc, xref)
                if pix.n - pix.alpha >= 4:  # CMYK -> RGB
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                if pix.alpha:  # drop alpha for plain PNG
                    base = fitz.Pixmap(fitz.csRGB, pix)
                    pix = base
                pix.save(str(out_path))
                saved = out_path.exists()
            except Exception:  # noqa: BLE001 - non-fatal per image
                saved = False
            images.append({"xref": int(xref), "name": name, "saved": bool(saved)})

        # page PNG preview
        pix = page.get_pixmap(matrix=mat, alpha=False)
        page_png = page_dir / f"page_{pno + 1:03d}.png"
        pix.save(str(page_png))

        pages.append({
            "page": pno + 1,
            "text": raw_text,
            "blocks": blocks,
            "images": images,
            "page_png": str(page_png),
        })

        # markers for text dump
        text_lines.append(f"===== PAGE {pno + 1} =====\n{raw_text}")

        # captions
        for line in raw_text.splitlines():
            cm = CAPTION_RE.match(line)
            if cm:
                num = cm.group(2) or cm.group(3)
                captions.append({
                    "page": pno + 1,
                    "label": f"Fig{num}",
                    "raw": line.strip(),
                    "caption_text": (cm.group(4) or "").strip(),
                })
            sm = SECTION_RE.match(line)
            if sm:
                sections.append({"name": sm.group(1), "page": pno + 1})

        # inline figure references: strip caption lines first
        non_caption = "\n".join(
            l for l in raw_text.splitlines() if not CAPTION_RE.match(l)
        )
        for m in INLINE_FIG_RE.finditer(non_caption):
            inline_refs.append({
                "page": pno + 1,
                "label": norm_fig_label(m.group(0)),
                "raw": m.group(0),
                "context": non_caption[max(0, m.start() - 120): m.end() + 120]
                               .replace("\n", " ").strip(),
            })

    doc.close()
    return pages, captions, sections, inline_refs, text_lines


def extract_with_poppler(pdf: str, out_dir: Path, dpi: int):
    """Fallback used only when PyMuPDF cannot be imported."""
    import subprocess  # noqa: PLC0415
    page_dir = out_dir / "pages"
    page_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    def run(cmd):
        proc = subprocess.run(cmd, capture_output=True, text=True)  # noqa: S603
        if proc.returncode != 0:
            raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
                               f"{proc.stderr[:2000]}")
        return proc.stdout

    txt = run(["pdftotext", "-layout", pdf, "-"])
    pages = [p for p in txt.split("\f") if p.strip()]
    text_lines = []
    captions = []
    sections = []
    inline_refs = []
    for i, p in enumerate(pages, 1):
        text_lines.append(f"===== PAGE {i} =====\n{p}")
        page_png_name = f"page_{i:03d}.png"
        run(["pdftoppm", "-png", "-r", str(dpi), "-f", str(i), "-l", str(i),
             pdf, str(page_dir / "page")])
    return (
        [{"page": i, "text": p, "blocks": [], "images": [],
          "page_png": str(page_dir / f"page_{i:03d}.png")} for i, p in enumerate(pages, 1)],
        captions, sections, inline_refs, text_lines,
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract traceable text/layout from a paper PDF.")
    ap.add_argument("pdf", help="Path to the research paper PDF.")
    ap.add_argument("out_dir", help="Directory to write extraction outputs.")
    ap.add_argument("--dpi", type=int, default=150, help="Page render DPI (default 150).")
    args = ap.parse_args(argv)

    pdf = Path(args.pdf)
    out_dir = Path(args.out_dir)
    if not pdf.exists():
        print(f"[parse_paper] ERROR: PDF not found: {pdf}", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        doc = load_pdf(str(pdf))
        use_pymupdf = True
    except RuntimeError as exc:
        print(f"[parse_paper] WARN: pymupdf unavailable -> poppler fallback. ({exc})",
              file=sys.stderr)
        use_pymupdf = False
        doc = None

    try:
        if use_pymupdf:
            pages, captions, sections, inline_refs, text_lines = extract_with_pymupdf(
                str(pdf), out_dir, args.dpi, doc)
        else:
            pages, captions, sections, inline_refs, text_lines = extract_with_poppler(
                str(pdf), out_dir, args.dpi)
    except Exception as exc:  # noqa: BLE001
        print(f"[parse_paper] ERROR during extraction: {exc}", file=sys.stderr)
        return 3

    (out_dir / "paper_text.txt").write_text("\n\n".join(text_lines), encoding="utf-8")

    extraction = {
        "pdf": str(pdf),
        "page_count": len(pages),
        "dpi": args.dpi,
        "sections": sections,
        "figure_captions": captions,
        "inline_figure_refs": inline_refs,
        "pages": pages,
    }
    (out_dir / "extraction.json").write_text(
        json.dumps(extraction, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[parse_paper] OK: {len(pages)} pages, {len(captions)} figure captions, "
          f"{len(sections)} sections detected.")
    print(f"[parse_paper] text  -> {out_dir / 'paper_text.txt'}")
    print(f"[parse_paper] map   -> {out_dir / 'extraction.json'}")
    print(f"[parse_paper] pages -> {out_dir / 'pages'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())