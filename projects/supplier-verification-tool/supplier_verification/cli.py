"""Command-line interface.

Example:
    python -m supplier_verification examples/suppliers.synthetic.json \
        --out-dir examples/out

Errors are written for humans: what went wrong, and how to fix the input.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .core import assess_suppliers, recommendation
from .excel import write_excel
from .loaders import load_input
from .report import render_html, render_markdown


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="supplier-verification",
        description="Generate a China supplier desktop-verification report "
                    "(Excel comparison + English Markdown/HTML report) from JSON/CSV data "
                    "you collected from public sources and supplier replies.")
    parser.add_argument("input", help="input .json or .csv file (see examples/)")
    parser.add_argument("--out-dir", default="out", help="output directory (default: out)")
    parser.add_argument("--formats", default="xlsx,md,html",
                        help="comma-separated: xlsx,md,html (default: all three)")
    parser.add_argument("--reference-year", type=int, default=None,
                        help="year used for company-age checks (default: current year)")
    parser.add_argument("--product", default=None, help="override meta.product (useful for CSV)")
    parser.add_argument("--required-certifications", default=None,
                        help="comma-separated, e.g. 'OEKO-TEX,CE' (useful for CSV)")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    unknown = [f for f in formats if f not in ("xlsx", "md", "html")]
    if unknown:
        print(f"error: unknown format(s) {', '.join(unknown)} -- use xlsx, md and/or html.",
              file=sys.stderr)
        return 2
    try:
        meta, suppliers = load_input(args.input)
    except FileNotFoundError:
        print(f"error: input file not found: {args.input}\n"
              "Check the path, or start from examples/suppliers.synthetic.json.",
              file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: {args.input} is not valid JSON ({exc}).\n"
              "Fix the JSON syntax (a trailing comma is the usual culprit) and re-run.",
              file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: invalid input -- {exc}\n"
              "See docs/input-schema.md for the expected fields.", file=sys.stderr)
        return 2

    if args.product:
        meta["product"] = args.product
    if args.required_certifications:
        meta["required_certifications"] = [c.strip() for c in
                                           args.required_certifications.split(",") if c.strip()]

    assessments = assess_suppliers(suppliers, meta, reference_year=args.reference_year)
    generated = date.today().isoformat()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    if "xlsx" in formats:
        written.append(write_excel(meta, assessments, out_dir / "verification.xlsx", generated))
    if "md" in formats:
        path = out_dir / "report.md"
        path.write_text(render_markdown(meta, assessments, generated), encoding="utf-8")
        written.append(path)
    if "html" in formats:
        path = out_dir / "report.html"
        path.write_text(render_html(meta, assessments, generated), encoding="utf-8")
        written.append(path)

    print(f"Compared {len(assessments)} supplier(s) for: {meta.get('product', 'unspecified product')}")
    for a in sorted(assessments, key=lambda x: -x.score):
        print(f"  {a.band:6s} {a.score:3d}/100  {a.supplier.company_name}")
    rec = recommendation(assessments)
    print(f"Recommendation: {rec.supplier.company_name}" if rec
          else "Recommendation: none (all Red -- do not pay yet)")
    for path in written:
        print(f"Wrote {path}")
    if any(str(p).endswith(".csv") for p in written):
        print("note: openpyxl is not installed, so the Excel workbook was written as CSV. "
              "Install it with: pip install openpyxl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
