#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_manifest.py — enforce page-level traceability and science checks.

This encodes the hard-science and provenance rules the deck must satisfy
before build/render: every claim is anchored; every figure has a source;
figure numbers match the paper's captions; attribution separates own work
from prior work; over-conclusion wording is flagged for review.

Hard errors block delivery (exit 2). Warnings are reported but do not block;
the agent reads them from the report and fixes or acknowledges them.

Usage
-----
    python validate_manifest.py <manifest.json> <out_report.json> \
        [--extraction extraction.json] [--case case.json] [--strict-figure]

--strict-figure  treats a referenced figure label missing from the paper's
                caption list as a hard error (图号错配). Default is on.
"""

import argparse
import json
import re
import sys
from pathlib import Path

OVER_CONCLUSION_PATTERNS = [
    r"\bprove[sd]?\b", r"\bproven\b", r"\bdefinitively\b",
    r"\bfirst[- ]time\b", r"\bfirst[- ]ever\b", r"\bunprecedented\b",
    r"\bfully\s+elucidat", r"\b彻底", r"\b完全", r"\b证明", r"\b证实",
    r"\b首创", r"\b首次", r"\b严格证明",
]
OVER_CONCLUSION_RE = re.compile("|".join(OVER_CONCLUSION_PATTERNS), re.IGNORECASE)

# roles whose content is about prior work / context
PRIOR_ROLES = {"motivation", "problem", "background", "related_work", "prior"}
OWN_ROLES = {"results", "method"}

REQUIRED_SLIDE_FIELDS = [
    "id", "role", "title", "claim", "evidence", "notes", "transition",
    "attribution",
]


def em(code, msg, slide=None, field=None):
    d = {"code": code, "msg": msg}
    if slide is not None:
        d["slide"] = slide
    if field is not None:
        d["field"] = field
    return d


def validate(manifest_path, extraction=None, case=None, strict_figure=True):
    data = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    errors, warnings = [], []
    meta = data.get("meta", {})
    slides = data.get("slides", [])

    if not slides:
        errors.append(em("EMPTY_SLIDES", "slides list is empty"))

    # -------- contract cross-check
    if case is not None:
        contract = case.get("output_contract", {}) or {}
        c_page = contract.get("page_count") or contract.get("slides") or \
            contract.get("页数") or contract.get("page")
        if c_page is not None:
            if meta.get("page_count") != int(c_page):
                errors.append(em(
                    "PAGE_COUNT_MISMATCH",
                    f"manifest page_count {meta.get('page_count')} != "
                    f"contract page_count {c_page}"))
        c_dur = contract.get("duration_min") or contract.get("时长") or \
            contract.get("min")
        if c_dur is not None and meta.get("duration_min") != int(c_dur):
            warnings.append(em(
                "DURATION_MISMATCH",
                f"manifest duration {meta.get('duration_min')} != contract {c_dur}"))

    # slide count equals declared page_count
    if meta.get("page_count") and len(slides) != int(meta["page_count"]):
        errors.append(em(
            "SLIDE_COUNT_MISMATCH",
            f"manifest declares {meta['page_count']} pages but has {len(slides)} slides"))

    # -------- extraction context for figure checks
    caption_labels = set()
    paper_page_count = None
    if extraction:
        paper_page_count = extraction.get("page_count")
        for c in extraction.get("figure_captions", []):
            caption_labels.add(c.get("label"))
        # also warn on in-text refs without captions (may indicate missing fig)
        ref_labels = {r.get("label") for r in extraction.get("inline_figure_refs", [])}
        orphan_refs = sorted(ref_labels - caption_labels)
        if orphan_refs:
            warnings.append(em(
                "ORPHAN_INLINE_FIGREF",
                f"in-text figure refs without a matching caption: {orphan_refs}"))

    seen_ids = set()
    role_set = set()
    for s in slides:
        sid = s.get("id")
        if sid in seen_ids:
            errors.append(em("DUPLICATE_ID", f"duplicate slide id {sid}", sid))
        seen_ids.add(sid)
        role_set.add(s.get("role"))

        for f in REQUIRED_SLIDE_FIELDS:
            if f not in s or s[f] in (None, ""):
                errors.append(em("MISSING_FIELD", f"missing '{f}'", sid, f))

        ev = s.get("evidence", {}) or {}
        page = ev.get("page")
        if page is not None:
            try:
                page = int(page)
            except (TypeError, ValueError):
                errors.append(em("BAD_EVIDENCE_PAGE",
                                 f"evidence.page not int: {page!r}", sid, "evidence.page"))
                page = None
            if page is not None:
                if page < 1:
                    errors.append(em("BAD_EVIDENCE_PAGE",
                                     f"evidence.page < 1: {page}", sid, "evidence.page"))
                if paper_page_count and page > paper_page_count:
                    errors.append(em("EVIDENCE_PAGE_OUT_OF_RANGE",
                                     f"evidence.page {page} > paper pages "
                                     f"{paper_page_count}", sid, "evidence.page"))
        else:
            errors.append(em("MISSING_FIELD", "evidence.page required", sid,
                             "evidence.page"))

        if not (ev or {}).get("anchor"):
            errors.append(em("MISSING_FIELD", "evidence.anchor required", sid,
                             "evidence.anchor"))

        # -------- attribution sanity
        role = s.get("role")
        attr = s.get("attribution")
        if role in PRIOR_ROLES and attr == "own":
            warnings.append(em("SUSPECT_ATTRIBUTION",
                               f"'{role}' slide marked 'own'; context should be "
                               f"prior/mixed", sid, "attribution"))
        if role in OWN_ROLES and attr == "prior":
            warnings.append(em("SUSPECT_ATTRIBUTION",
                               f"'{role}' slide marked 'prior'; check whether it "
                               f"mis-attributes the paper's own result", sid,
                               "attribution"))

        # -------- over-conclusion wording
        text = " ".join([str(s.get("claim", "")),
                         " ".join(str(b) for b in (s.get("bullets") or []))])
        hit = OVER_CONCLUSION_RE.search(text)
        if hit:
            acknowledged = "hedged" in (s.get("flags") or []) or \
                bool((s.get("flags") or []))
            warnings.append(em(
                "OVER_CONCLUSION_RISK",
                f"absolute wording '{hit.group(0)}' in slide; hedge it or add a "
                f"flag explaining the scope", sid, "claim"))

        # -------- figure provenance
        for i, fig in enumerate(s.get("figures", []) or []):
            fkey = f"figures[{i}]"
            kind = fig.get("kind")
            label = fig.get("label")
            if not label:
                errors.append(em("MISSING_FIELD", "figure label required", sid,
                                 f"figures[{i}].label"))
            if kind == "reuse_original":
                if not fig.get("image_path"):
                    errors.append(em("MISSING_FIELD",
                                     "reuse_original needs image_path", sid,
                                     f"figures[{i}].image_path"))
                if strict_figure and label and extraction and \
                        label.startswith("Fig") and label not in caption_labels:
                    errors.append(em(
                        "FIGURE_LABEL_MISMATCH",
                        f"figure label '{label}' not found in paper captions "
                        f"{sorted(caption_labels)}", sid, f"figures[{i}].label"))
                if label and fig.get("page") is None:
                    warnings.append(em("FIG_SOURCE_PAGE_MISSING",
                                       "reuse figure should record page", sid,
                                       f"figures[{i}].page"))
            elif kind == "redraw":
                if not fig.get("data_source"):
                    errors.append(em("MISSING_FIELD",
                                     "redraw needs data_source (table/row/column)",
                                     sid, f"figures[{i}].data_source"))
                if not fig.get("image_path"):
                    errors.append(em("MISSING_FIELD", "redraw needs image_path",
                                     sid, f"figures[{i}].image_path"))
                if not fig.get("units"):
                    warnings.append(em("REDRAW_UNITS_MISSING",
                                       "redraw should record units/axis scale",
                                       sid, f"figures[{i}].units"))
            else:
                warnings.append(em("UNKNOWN_FIG_KIND",
                                   f"unknown figure kind {kind!r}", sid,
                                   f"figures[{i}].kind"))

    # -------- coverage of slide roles
    if slides and len(slides) >= 6:
        for need in ("problem", "method", "results", "limitation"):
            if need not in role_set:
                warnings.append(em("ROLE_NOT_COVERED",
                                   f"deck has no explicit '{need}' slide"))

    ok = not errors
    report = {
        "ok": ok,
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "slides": len(slides),
            "figure_entries": sum(len(s.get("figures", []) or []) for s in slides),
            "roles": sorted(role_set),
            "traceability": "complete" if ok else "failed",
        },
    }
    return ok, report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate a deck manifest.")
    ap.add_argument("manifest", help="Path to deck_manifest.json")
    ap.add_argument("out_report", help="Path to write validation report")
    ap.add_argument("--extraction", default=None, help="extraction.json from parse_paper.py")
    ap.add_argument("--case", default=None, help="Original case.json for contract check")
    ap.add_argument("--strict-figure", dest="strict_figure", action="store_true",
                    default=True, help="Treat figure label mismatch as an error")
    ap.add_argument("--no-strict-figure", dest="strict_figure", action="store_false")
    args = ap.parse_args(argv)

    extraction = None
    case = None
    try:
        if args.extraction:
            extraction = json.loads(Path(args.extraction).read_text(encoding="utf-8"))
        if args.case:
            case = json.loads(Path(args.case).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[validate_manifest] ERROR reading input: {exc}", file=sys.stderr)
        return 2

    try:
        ok, report = validate(args.manifest, extraction, case, args.strict_figure)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"[validate_manifest] ERROR: {exc}", file=sys.stderr)
        return 2

    Path(args.out_report).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    nerr, nwarn = len(report["errors"]), len(report["warnings"])
    print(f"[validate_manifest] {'PASS' if ok else 'FAIL'} errors={nerr} warnings={nwarn}")
    for e in report["errors"]:
        print(f"[validate_manifest]   ERR({e.get('slide', '-')}) {e['msg']}")
    for w in report["warnings"][:20]:
        print(f"[validate_manifest]   WARN({w.get('slide', '-')}) {w['msg']}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())