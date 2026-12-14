#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""evidence_md.py — render the per-page evidence sheet from the manifest.

Produces the human-recheckable table promised by the topic: one row per slide,
mapping page -> claim -> evidence (page/section/anchor) -> figure source ->
speaker note -> transition. Content is taken verbatim from deck_manifest.json;
this script only formats it.

Usage
-----
    python evidence_md.py <deck_manifest.json> <out.md>
"""

import argparse
import json
import sys
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render per-page evidence markdown.")
    ap.add_argument("manifest", help="deck_manifest.json")
    ap.add_argument("out_md", help="output markdown path")
    args = ap.parse_args(argv)

    try:
        data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[evidence_md] ERROR: {exc}", file=sys.stderr)
        return 2

    meta = data.get("meta", {})
    lines = [
        f"# 逐页证据与备注 — {meta.get('paper_title', '')}",
        "",
        f"- 听众：{meta.get('audience', '?')}｜时长：{meta.get('duration_min', '?')} 分钟"
        f"｜页数：{meta.get('page_count', '?')}",
        "",
        "| 页 | 主张 | 证据(页码/句) | 图表来源 | 讲解备注 | 转场 |",
        "|---|---|---|---|---|---|",
    ]
    for s in data.get("slides", []):
        ev = s.get("evidence", {}) or {}
        fig_src = "; ".join(
            f"{f.get('label', '?')}({f.get('kind', '?')}"
            + (f",p.{f['page']}" if f.get('page') is not None else "")
            + (f",{f.get('data_source', '')}" if f.get('data_source') else "")
            + ")" for f in (s.get("figures") or []))
        row = [
            str(s.get("id", "?")),
            str(s.get("claim", "")).replace("|", "\\|"),
            f"p.{ev.get('page', '?')} "
            f"{ev.get('section', '').replace('|', '\\|')} "
            f"{str(ev.get('anchor', '')).replace('|', '\\|')}",
            fig_src.replace("|", "\\|"),
            str(s.get("notes", "")).replace("\n", " ").replace("|", "\\|"),
            str(s.get("transition", "")).replace("|", "\\|"),
        ]
        lines.append("| " + " | ".join(row) + " |")

    Path(args.out_md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[evidence_md] OK {len(data.get('slides', []))} rows -> {args.out_md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())