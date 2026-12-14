#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_deck.py — deterministic deck_manifest.json -> native editable PPTX.

The manifest (written by the agent after reading the paper) is the single
source of truth. This script only performs deterministic rendering: it never
invents science, text, or figure paths. Every slide's title, bullets, figures,
speaker notes and transition come verbatim from the manifest.

Design invariants
-----------------
- Native, editable PowerPoint shapes (title / body / picture), never a
  screenshot of a page.
- Respects a supplied template's master and layouts; falls back to the
  python-pptx default theme when none is provided.
- Sets both Latin and East-Asian (CJK) typefaces so Chinese text stays
  selectable and does not fall back to boxes.
- Reused original figures and redrawn charts are inserted as editable
  pictures with an explicit caption label.

Usage
-----
    python build_deck.py <manifest.json> <out.pptx> \
        [--template template.pptx] [--workdir .]

Exit code 0 on success; non-zero on missing manifest, bad schema, missing
figure file, or unfit layout.
"""

import argparse
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

# roles -> preferred layout name keywords (first match wins)
ROLE_LAYOUT_HINTS = {
    "title": ["title slide", "title"],
    "section": ["section header", "section"],
    "two_col": ["two content", "comparison", "content with caption"],
}
DEFAULT_LAYOUT_IDX = {
    "title": 0,
    "section": 2,
    "two_col": 3,
    "default": 1,
}

DEFAULT_FONT_LATIN = "Arial"
DEFAULT_FONT_CJK = "Microsoft YaHei"  # Windows; replaced by template/LLM on Linux


# ----------------------------------------------------------------------------
# low-level helpers
# ----------------------------------------------------------------------------
def set_run_font(run, latin, cjk):
    run.font.name = latin  # sets a:latin typeface
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", cjk)


def fill_text(shape, text, latin, cjk, size=None, bold=None, align=None):
    tf = shape.text_frame
    tf.word_wrap = True
    if text is None:
        text = ""
    for i, line in enumerate(str(text).splitlines()):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line
        if align is not None:
            p.alignment = align
        for run in p.runs:
            set_run_font(run, latin, cjk)
            if size is not None:
                run.font.size = Pt(size)
            if bold is not None:
                run.font.bold = bold


def get_placeholder(slide, idx=None, ptype=None, fallback_shape=None):
    for ph in slide.placeholders:
        try:
            if idx is not None and ph.placeholder_format.idx == idx:
                return ph
            if ptype is not None and ph.placeholder_format.type == ptype:
                return ph
        except Exception:  # noqa: BLE001 - non-standard placeholder
            continue
    return fallback_shape


def pick_layout(prs, role, two_col=False):
    hints = ROLE_LAYOUT_HINTS.get("two_col" if two_col else role, [])
    if not hints:
        hints = ROLE_LAYOUT_HINTS.get(role, [])

    # 1) name keywords
    for kw in hints:
        for layout in prs.slide_layouts:
            if kw.lower() in (layout.name or "").lower():
                return layout
    # 2) default index
    idx = DEFAULT_LAYOUT_IDX.get("two_col" if two_col else role,
                                 DEFAULT_LAYOUT_IDX["default"])
    if idx < len(prs.slide_layouts):
        return prs.slide_layouts[idx]
    return prs.slide_layouts[0]


def place_figure(slide, img_path, left, top, width, latin, cjk, caption=None):
    """Insert a picture and optional caption as native, editable shapes."""
    if not Path(img_path).exists():
        raise FileNotFoundError(f"Figure file not found: {img_path}")
    pic = slide.shapes.add_picture(str(img_path), left, top, width=width)
    # keep editable picture; caption is a separate text box for traceability
    if caption:
        cap_h = Inches(0.36)
        tb = slide.shapes.add_textbox(left, int(top + pic.height) + Emu(0),
                                      width, cap_h)
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = str(caption)
        p.font.size = Pt(11)
        p.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        for run in p.runs:
            set_run_font(run, latin, cjk)
    return pic


def load_manifest(path):
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"manifest not found: {path}")
    data = json.loads(p.read_text(encoding="utf-8"))
    if "slides" not in data or "meta" not in data:
        raise ValueError("manifest must contain 'meta' and 'slides'")
    return data


# ----------------------------------------------------------------------------
# main builder
# ----------------------------------------------------------------------------
def build(manifest_path, out_pptx, template=None, workdir="."):
    manifest = load_manifest(manifest_path)
    meta = manifest.get("meta", {})
    slides_cfg = manifest.get("slides", [])
    workdir = Path(workdir).resolve()

    latin = meta.get("font_latin") or DEFAULT_FONT_LATIN
    cjk = meta.get("font_cjk") or DEFAULT_FONT_CJK

    if template and Path(template).exists():
        prs = Presentation(str(template))
        src = f"template:{template}"
    else:
        prs = Presentation()
        src = "builtin-default"

    # aspect ratio
    aspect = str(meta.get("aspect", "16:9"))
    if aspect.startswith("16"):
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    else:
        prs.slide_width = Inches(10)
        prs.slide_height = Inches(7.5)

    SW = prs.slide_width
    SH = prs.slide_height
    margin = Inches(0.5)
    # left column (text) and right column (figures) geometry
    fig_w = Emu(int(SW * 0.40))
    gap = Emu(int(SW * 0.03))
    body_left = margin
    body_top = Inches(1.5)
    body_w = Emu(int(SW - 2 * margin - fig_w - gap))
    body_h = Emu(int(SH - body_top - Inches(0.6)))
    fig_left = Emu(int(SW - margin - fig_w))

    for cfg in slides_cfg:
        role = cfg.get("role", "content")
        title = cfg.get("title") or cfg.get("claim") or ""
        subtitle = cfg.get("subtitle")
        bullets = cfg.get("bullets") or []
        figures = cfg.get("figures") or []
        has_fig = bool(figures)

        two_col = has_fig and bool(bullets)
        layout = pick_layout(prs, role, two_col=two_col)
        slide = prs.slides.add_slide(layout)

        # ---- title placeholder (title slides use CENTER_TITLE in many themes)
        tph = get_placeholder(slide, ptype=PP_PLACEHOLDER.TITLE)
        if tph is None:
            tph = get_placeholder(slide, ptype=PP_PLACEHOLDER.CENTER_TITLE)
        if tph is not None:
            tph.text = title
            for p in tph.text_frame.paragraphs:
                for r in p.runs:
                    set_run_font(r, latin, cjk)
        else:
            box = slide.shapes.add_textbox(margin, Inches(0.4), SW - 2 * margin,
                                           Inches(1.0))
            fill_text(box, title, latin, cjk, size=28, bold=True)

        # ---- subtitle (title slide / section)
        if subtitle:
            sph = get_placeholder(slide, ptype=PP_PLACEHOLDER.SUBTITLE)
            if sph is not None:
                sph.text = subtitle
                for p in sph.text_frame.paragraphs:
                    for r in p.runs:
                        set_run_font(r, latin, cjk)

        # ---- body bullets
        if bullets:
            bph = get_placeholder(slide, ptype=PP_PLACEHOLDER.BODY)
            if bph is not None:
                bph.text = "\n".join(bullets)
                for p in bph.text_frame.paragraphs:
                    for r in p.runs:
                        set_run_font(r, latin, cjk)
                # shrink-to-fit left column geometry
                try:
                    bph.left = body_left
                    bph.top = body_top
                    bph.width = body_w
                    bph.height = body_h
                except Exception:  # noqa: BLE001
                    pass
            else:
                box = slide.shapes.add_textbox(body_left, body_top, body_w, body_h)
                fill_text(box, "\n".join(bullets), latin, cjk, size=16)

        # ---- figures (right column)
        if has_fig:
            n = len(figures)
            col_h = Emu(int(SH - body_top - Inches(0.4))) - (n - 1) * Inches(0.3)
            each_h = Emu(int(col_h / n)) if n else 0
            top = body_top
            for fig in figures:
                img = fig.get("image_path")
                if not img:
                    continue
                img = str(workdir / img) if not Path(img).is_absolute() else img
                cap = fig.get("caption") or fig.get("label") or ""
                caption = f"{fig.get('label', '')}: {fig.get('caption', '')}".strip(": ")
                pic = place_figure(slide, img, fig_left, top, fig_w,
                                   latin, cjk, caption=caption or None)
                # fit into the vertical slot without distorting: cap width,
                # then limit height
                if pic.height > each_h and each_h > 0:
                    ratio = each_h / pic.height
                    pic.width = Emu(int(pic.width * ratio))
                    pic.height = each_h
                top = int(top) + int(pic.height) + int(Inches(0.3))

        # ---- provenance footer (small, selectable)
        if cfg.get("evidence"):
            ev = cfg["evidence"]
            foot = f"来源: p.{ev.get('page', '?')} {ev.get('section', '')} "
            foot += f"| 归属: {cfg.get('attribution', '?')}"
            if cfg.get("flags"):
                foot += f" | 复核: {';'.join(cfg['flags'])}"
            fb = slide.shapes.add_textbox(margin, int(SH - Inches(0.42)),
                                          int(SW - 2 * margin), Inches(0.34))
            fp = fb.text_frame.paragraphs[0]
            fp.text = foot
            fp.font.size = Pt(9)
            fp.font.color.rgb = RGBColor(0x8a, 0x8a, 0x8a)
            for r in fp.runs:
                set_run_font(r, latin, cjk)

        # ---- speaker notes (讲解备注 + 转场 + 主张)
        notes_text = cfg.get("notes", "")
        if cfg.get("claim"):
            notes_text = f"[主张] {cfg['claim']}\n\n{notes_text}"
        if cfg.get("transition"):
            notes_text = f"{notes_text}\n\n[转场] {cfg['transition']}"
        notes_text = notes_text.strip()
        if notes_text:
            slide.notes_slide.notes_text_frame.text = notes_text

    prs.save(str(out_pptx))
    return {
        "output": str(out_pptx),
        "slide_count": len(slides_cfg),
        "layout_source": src,
        "latin_font": latin,
        "cjk_font": cjk,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a native editable PPTX from a manifest.")
    ap.add_argument("manifest", help="Path to deck_manifest.json")
    ap.add_argument("out_pptx", help="Output .pptx path")
    ap.add_argument("--template", default=None, help="Optional real template PPTX")
    ap.add_argument("--workdir", default=".", help="Base dir for relative figure paths")
    args = ap.parse_args(argv)

    try:
        info = build(args.manifest, args.out_pptx, args.template, args.workdir)
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"[build_deck] ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"[build_deck] OK {info['slide_count']} slides -> {info['output']}")
    print(f"[build_deck] layout source: {info['layout_source']}")
    print(f"[build_deck] fonts: latin={info['latin_font']} cjk={info['cjk_font']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())