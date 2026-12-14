#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_result.py — assemble result.json preserving case_id and output_contract.

The final result must keep every original output_contract field unchanged, so
this script deep-copies it and adds: status, deliverables (paths that exist),
provenance summary, sources, uncertainty, limitations and change records.
Nothing here is invented: all values come from the provided JSON files or the
actual output directory listing.

Usage
-----
    python make_result.py \
        --case case.json \
        --manifest deck_manifest.json \
        --validation validation.json \
        --render render_report.json \
        --out-dir /app/output \
        --result /app/output/result.json \
        [--evidence-dir /app/output/evidence] \
        [--status complete|partial|failed] \
        [--uncertainty "..."]

Changes are read from an optional `--changes changes.json` list, or from the
manifest under `meta.changes`.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def _jload(path):
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def build_result(case, manifest, validation, render, out_dir, evidence_dir,
                 status, uncertainty, changes):
    case_id = case.get("case_id") or case.get("id") or Path(
        case.get("_path", "case.json")).stem
    contract = case.get("output_contract", {}) or {}

    meta = (manifest or {}).get("meta", {})
    slides = (manifest or {}).get("slides", [])
    provenance = (manifest or {}).get("provenance", {})

    # deliverables = every file actually present in out_dir (relative paths)
    out_dir_p = Path(out_dir)
    deliverables = []
    if out_dir_p.exists():
        for p in sorted(out_dir_p.rglob("*")):
            if p.is_file() and p.name != "result.json":
                deliverables.append(str(p.relative_to(out_dir_p)).replace("\\", "/"))

    result = {
        "case_id": str(case_id),
        "output_contract": contract,  # preserved verbatim via JSON round-trip
        "status": status,
        "meta": {
            "paper_title": meta.get("paper_title"),
            "audience": meta.get("audience"),
            "duration_min": meta.get("duration_min"),
            "page_count": meta.get("page_count"),
            "language": meta.get("language"),
        },
        "deliverables": deliverables,
        "provenance": {
            "contributions": provenance.get("contributions", []),
            "prior_work": provenance.get("prior_work", []),
            "limitations": provenance.get("limitations", []),
        },
        "sources": {
            "paper": case.get("paper") or case.get("input_pdf") or
                     (manifest or {}).get("sources", {}).get("paper"),
            "extraction": (manifest or {}).get("sources", {}).get("extraction"),
            "template": (manifest or {}).get("sources", {}).get("template"),
            "files": case.get("files") or case.get("input_files"),
        },
        "validation": validation,
        "render": {
            "pdf": (render or {}).get("pdf"),
            "png_pages": (render or {}).get("png_pages"),
            "renderer": (render or {}).get("renderer"),
            "rendered_pages": (render or {}).get("rendered_pages"),
        },
        "uncertainty": uncertainty or "",
        "limitations": (manifest or {}).get("limitations_notes", []),
        "changes": changes or meta.get("changes", []),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence_dir": evidence_dir,
    }
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Assemble result.json.")
    ap.add_argument("--case", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--validation", default=None)
    ap.add_argument("--render", default=None)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--evidence-dir", default=None)
    ap.add_argument("--status", default="complete",
                    choices=["complete", "partial", "failed"])
    ap.add_argument("--uncertainty", default=None)
    ap.add_argument("--changes", default=None, help="path to changes.json list")
    args = ap.parse_args(argv)

    case = _jload(args.case)
    if case is None:
        print(f"[make_result] ERROR: case.json not readable: {args.case}", file=sys.stderr)
        return 2
    manifest = _jload(args.manifest) or {}
    validation = _jload(args.validation)
    render = _jload(args.render)
    changes = _jload(args.changes) if args.changes else None

    result = build_result(case, manifest, validation, render, args.out_dir,
                          args.evidence_dir, args.status, args.uncertainty, changes)

    out = Path(args.result)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[make_result] OK status={args.status} deliverables={len(result['deliverables'])} "
          f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())