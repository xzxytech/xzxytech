"""Command-line interface: draft in, fact-check workbook + report out."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .core import claims_from_csv, claims_from_lines, dedupe_claims, extract_claims, summarise
from .report import build_sheets, claims_csv, markdown_report
from .xlsx_writer import write_xlsx


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="factcheck",
        description=(
            "Turn AI-generated or human draft text into a structured "
            "fact-check workbook: extracted claims, transparent risk "
            "grades, suggested primary sources, and verdict/evidence "
            "columns for a human reviewer. The tool does not decide "
            "whether any claim is true."
        ),
    )
    parser.add_argument("input", help="Draft to check: .md/.txt prose, or a .csv of claims")
    parser.add_argument(
        "--mode",
        choices=["auto", "extract", "claims"],
        default="auto",
        help="auto: .csv = claims list, .md/.txt = extract from prose. "
             "extract: force prose extraction. claims: one claim per line/row.",
    )
    parser.add_argument("--xlsx", help="Excel workbook path (default: <input>_fact_check.xlsx)")
    parser.add_argument("--md", help="Markdown report path (default: <input>_fact_check.md)")
    parser.add_argument("--csv", help="Also write the claims table as CSV to this path")
    parser.add_argument("--title", help="Report title (default: input file name)")
    return parser


def load_claims(text: str, suffix: str, mode: str):
    if mode == "claims" and suffix == ".csv":
        return claims_from_csv(text)
    if mode == "claims":
        return claims_from_lines(text)
    if mode == "extract":
        return extract_claims(text)
    # auto
    if suffix == ".csv":
        return claims_from_csv(text)
    return extract_claims(text)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"error: input file not found: {input_path}", file=sys.stderr)
        return 2
    try:
        text = input_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read {input_path} as UTF-8 text: {exc}", file=sys.stderr)
        return 2

    raw_claims = load_claims(text, input_path.suffix.casefold(), args.mode)
    claims, duplicates = dedupe_claims(raw_claims)
    summary = summarise(claims, duplicates)
    title = args.title or input_path.stem.replace("_", " ").replace("-", " ")
    generated_on = date.today().isoformat()

    xlsx_path = Path(args.xlsx) if args.xlsx else input_path.with_name(
        f"{input_path.stem}_fact_check.xlsx")
    md_path = Path(args.md) if args.md else input_path.with_name(
        f"{input_path.stem}_fact_check.md")
    for path in (xlsx_path, md_path, Path(args.csv) if args.csv else None):
        if path is not None and path.parent != Path(""):
            path.parent.mkdir(parents=True, exist_ok=True)

    write_xlsx(xlsx_path, build_sheets(
        claims, title=title, input_name=input_path.name,
        generated_on=generated_on, duplicates_removed=duplicates))
    md_path.write_text(markdown_report(
        claims, title=title, input_name=input_path.name,
        generated_on=generated_on, duplicates_removed=duplicates), encoding="utf-8")
    print(f"wrote Excel workbook -> {xlsx_path}")
    print(f"wrote Markdown report -> {md_path}")
    if args.csv:
        Path(args.csv).write_text(claims_csv(claims), encoding="utf-8")
        print(f"wrote claims CSV -> {args.csv}")

    print(
        f"claims {summary['total']} "
        f"(High {summary['high']} / Medium {summary['medium']} / Low {summary['low']}; "
        f"{duplicates} duplicate(s) removed) — "
        "risk grades prioritise human checking; they are not verdicts."
    )
    if summary["total"] == 0:
        print(
            "warning: no checkable claims extracted. The workbook is an empty "
            "template — check the input, or supply claims with --mode claims.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
