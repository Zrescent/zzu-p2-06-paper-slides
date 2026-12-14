#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""read_deck.py — dump an existing PPTX's structure for adaptation editing.

Before adapting an existing deck (changing audience/duration/page count or
restyling), the agent must read the starting draft. This script reports, per
slide: layout name, title/subtitle/body text, speaker notes, and an inventory
of native shapes/images, so edits start from the actual original.

Placeholders are identified by placeholder type (not by guessy shape name), so
title/body split stays reliable across templates.

Usage
-----
    python read_deck.py <deck.pptx> <out.json>
"""

import argparse
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

TEXT_TYPES = {
    PP_PLACEHOLDER.TITLE: "title",
    PP_PLACEHOLDER.CENTER_TITLE: "title",  # title-slide / section-header title
    PP_PLACEHOLDER.SUBTITLE: "subtitle",
    PP_PLACEHOLDER.BODY: "body",
    PP_PLACEHOLDER.OBJECT: "object",
}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Dump PPTX structure to JSON.")
    ap.add_argument("pptx", help="Existing deck to read")
    ap.add_argument("out_json", help="Output JSON path")
    args = ap.parse_args(argv)

    p = Path(args.pptx)
    if not p.exists():
        print(f"[read_deck] ERROR: not found: {p}", file=sys.stderr)
        return 2

    prs = Presentation(str(p))
    slides = []
    for idx, slide in enumerate(prs.slides, 1):
        title_text = ""
        subtitle_text = ""
        body_parts = []
        other_text = []

        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = "\n".join(para.text for para in shape.text_frame.paragraphs).strip()
                if not txt:
                    continue
                try:
                    ptype = shape.placeholder_format.type
                    kind = TEXT_TYPES.get(ptype)
                except Exception:  # noqa: BLE001 - not a placeholder
                    kind = None
                if kind == "title":
                    title_text = txt
                elif kind == "subtitle":
                    subtitle_text = txt
                elif kind in ("body", "object"):
                    body_parts.append(txt)
                else:
                    other_text.append(txt)

        shapes = []
        pictures = []
        for shape in slide.shapes:
            try:
                stype_s = str(shape.shape_type)
            except Exception:  # noqa: BLE001
                stype_s = "?"
            rec = {
                "name": shape.name,
                "shape_type": stype_s,
                "has_text": bool(shape.has_text_frame),
                "is_placeholder": False,
                "left": shape.left, "top": shape.top,
                "width": shape.width, "height": shape.height,
            }
            try:
                _ = shape.placeholder_format.type
                rec["is_placeholder"] = True
            except Exception:  # noqa: BLE001
                pass
            shapes.append(rec)
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures.append({
                    "name": shape.name,
                    "left": shape.left, "top": shape.top,
                    "width": shape.width, "height": shape.height,
                })

        notes = ""
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text or ""

        slides.append({
            "index": idx,
            "layout_name": slide.slide_layout.name,
            "title": title_text,
            "subtitle": subtitle_text,
            "body": "\n".join(body_parts).strip(),
            "other_text": other_text,
            "notes": notes,
            "shape_count": len(shapes),
            "picture_count": len(pictures),
            "shapes": shapes,
            "pictures": pictures,
        })

    out = {
        "pptx": str(p),
        "slide_size": {"width": prs.slide_width, "height": prs.slide_height},
        "slide_count": len(slides),
        "slides": slides,
    }
    Path(args.out_json).write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    print(f"[read_deck] OK {len(slides)} slides -> {args.out_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())