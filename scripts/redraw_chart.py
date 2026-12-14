#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""redraw_chart.py — render a clean, data-driven chart from a spec JSON.

This is the "redrawable data" half of the figure policy: when a slide should
show a result that can be reconstructed from the paper's data (tables, numbers
stated in text), the agent writes a small chart_spec with an explicit source
for each series and unit/labels, and this script renders a reproducible PNG
and SVG. Original figures, by contrast, are reused as source-page crops/exports
by build_deck.py and are never re-rasterised.

chart_spec.json
---------------
{
  "chart_type": "line|bar|scatter",
  "title": "Cell viability over time",
  "x": {"label": "Time (h)", "values": [0, 1, 2, 3]},
  "series": [
    {"label": "Control", "values": [1.0,0.9,0.8,0.7], "error": [0.05,0.05,...],
     "data_source": "Table 1, col 2"}
  ],
  "y": {"label": "Viability", "units": "a.u."},
  "font_latin": "Arial", "font_cjk": "Noto Sans CJK SC",
  "size_inch": [7, 4], "dpi": 200
}

Usage
-----
    python redraw_chart.py <chart_spec.json> <out_prefix>
Writes <out_prefix>.png (high-DPI raster) and <out_prefix>.svg (editable vector).
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def render(spec, out_prefix):
    ctype = spec.get("chart_type", "line")
    x_vals = list(spec["x"]["values"])
    series = spec.get("series", [])
    xpos = list(range(len(x_vals)))

    w, h = spec.get("size_inch", [7, 4])
    fig, ax = plt.subplots(figsize=(w, h))

    for s in series:
        label = s.get("label", "")
        vals = list(s["values"])
        err = s.get("error")
        if ctype == "bar":
            ax.bar(xpos, vals, yerr=err, capsize=3, label=label)
        elif ctype == "scatter":
            ax.errorbar(xpos, vals, yerr=err, fmt="o", capsize=3, label=label)
        else:  # line
            ax.plot(xpos, vals, marker="o", label=label)
            if err:
                ax.fill_between(xpos,
                                [v - e for v, e in zip(vals, err)],
                                [v + e for v, e in zip(vals, err)],
                                alpha=0.15)

    ax.set_xticks(xpos)
    ax.set_xticklabels([str(v) for v in x_vals])
    ax.set_xlabel(str(spec["x"].get("label", "x")))
    ylabel = str(spec.get("y", {}).get("label", "y"))
    if spec.get("y", {}).get("units"):
        ylabel += f" ({spec['y']['units']})"
    ax.set_ylabel(ylabel)
    ax.set_title(str(spec.get("title", "")))
    if any(s.get("label") for s in series):
        ax.legend(loc="best")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()

    fig.savefig(f"{out_prefix}.png", dpi=spec.get("dpi", 200))
    fig.savefig(f"{out_prefix}.svg")
    plt.close(fig)
    return f"{out_prefix}.png", f"{out_prefix}.svg", 200


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render a data-driven chart from spec JSON.")
    ap.add_argument("spec", help="chart_spec.json")
    ap.add_argument("out_prefix", help="output path prefix (no extension)")
    args = ap.parse_args(argv)

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[redraw_chart] ERROR: {exc}", file=sys.stderr)
        return 2
    try:
        png, svg, dpi = render(spec, args.out_prefix)
    except Exception as exc:  # noqa: BLE001
        print(f"[redraw_chart] ERROR: {exc}", file=sys.stderr)
        return 3
    print(f"[redraw_chart] OK dpi={dpi} -> {png}")
    print(f"[redraw_chart] OK svg       -> {svg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())