"""Command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

from .core import OUTPUT_FIELDS, check_homepage_live, run_pipeline, write_csv
from .xlsx_writer import write_xlsx

__version__ = "1.0.0"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="leadlist",
        description=(
            "Clean, deduplicate and validate a B2B company list "
            "(public company-level data only; no scraping, no personal data)."
        ),
    )
    parser.add_argument("input", help="raw company list CSV (messy is fine)")
    parser.add_argument(
        "-o", "--output", default="cleaned_leads.csv",
        help="cleaned CSV output path (default: cleaned_leads.csv)",
    )
    parser.add_argument(
        "--xlsx", metavar="PATH",
        help="also write an Excel workbook (Leads + Summary + Merged duplicates)",
    )
    parser.add_argument(
        "--report", metavar="PATH",
        help="also write a JSON run report (counts, grades, merge log)",
    )
    parser.add_argument(
        "--check-live", action="store_true",
        help=(
            "opt-in: one HTTP status request to each client-supplied "
            "homepage (no crawling). Off by default."
        ),
    )
    parser.add_argument(
        "--verified-date", metavar="YYYY-MM-DD",
        help="verification date stamped on every row (default: today)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"error: input file not found: {input_path}", file=sys.stderr)
        return 2
    verified = None
    if args.verified_date:
        try:
            verified = date.fromisoformat(args.verified_date)
        except ValueError:
            print("error: --verified-date must be YYYY-MM-DD", file=sys.stderr)
            return 2

    def polite_checker(url: str) -> str:
        status = check_homepage_live(url)
        time.sleep(0.5)  # be polite: max ~2 homepage checks per second
        return status

    try:
        result = run_pipeline(
            input_path,
            check_live=args.check_live,
            verified_date=verified,
            live_checker=polite_checker,
        )
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not result.rows:
        print(
            "warning: no company rows found. Check that the CSV has a header "
            "row (e.g. Company Name, Website, Industry, Country) and at "
            "least one data row.",
            file=sys.stderr,
        )
    try:
        write_csv(result.rows, args.output)
    except OSError as exc:
        print(f"error: cannot write output file '{args.output}': {exc.strerror or exc}",
              file=sys.stderr)
        return 2
    print(f"wrote {len(result.rows)} cleaned rows -> {args.output}")

    if args.xlsx:
        s0 = result.summary
        summary_rows = [
            ["Input rows", str(s0["input_rows"])],
            ["Blank rows skipped", str(s0["blank_rows_skipped"])],
            ["Companies after deduplication", str(s0["records_after_dedupe"])],
            ["Duplicate rows merged", str(s0["duplicates_merged"])],
            ["Duplicate groups (see 'Merged duplicates' sheet)",
             str(s0["duplicate_groups"])],
            ["Grade A — complete, valid domain, source link",
             str(s0["grade_counts"]["A"])],
            ["Grade B — usable, some gaps", str(s0["grade_counts"]["B"])],
            ["Grade C — needs manual research", str(s0["grade_counts"]["C"])],
            ["Average completeness (0-100)", str(s0["average_completeness"])],
            ["Personal-data columns dropped (compliance)",
             ", ".join(s0["dropped_personal_columns"]) or "none"],
            ["Unmapped columns ignored",
             ", ".join(s0["unmapped_columns_ignored"]) or "none"],
            ["Live homepage check", "on" if s0["live_check"] else "off (default)"],
            ["Verification date", s0["verification_date"]],
            ["How to read grades",
             "A = ready to use; B = usable with flagged gaps; "
             "C = research before outreach. Every row lists its reasons."],
        ]
        merge_rows = [
            [
                m["company_name"], m["domain"],
                ", ".join(str(r) for r in m["merged_rows"]),
                str(m["kept_row"]), "; ".join(m["conflicts"]),
            ]
            for m in result.merge_log
        ]
        write_xlsx(args.xlsx, [
            ("Leads", OUTPUT_FIELDS,
             [[row.get(f, "") for f in OUTPUT_FIELDS] for row in result.rows]),
            ("Summary", ["metric", "value"], summary_rows),
            ("Merged duplicates",
             ["company_name", "domain", "merged_rows", "kept_row", "conflicts"],
             merge_rows),
        ])
        print(f"wrote Excel workbook -> {args.xlsx}")

    if args.report:
        Path(args.report).write_text(
            json.dumps(
                {"summary": result.summary, "merge_log": result.merge_log},
                indent=2, ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )
        print(f"wrote run report -> {args.report}")

    s = result.summary
    print(
        f"input {s['input_rows']} rows -> {s['records_after_dedupe']} companies "
        f"({s['duplicates_merged']} duplicates merged, "
        f"{s['blank_rows_skipped']} blank skipped) | "
        f"grades A={s['grade_counts']['A']} B={s['grade_counts']['B']} "
        f"C={s['grade_counts']['C']} | avg completeness {s['average_completeness']}/100"
    )
    if s["dropped_personal_columns"]:
        print(
            "dropped personal-data columns (compliance): "
            + ", ".join(s["dropped_personal_columns"])
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
