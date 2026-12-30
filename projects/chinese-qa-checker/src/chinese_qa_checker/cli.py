"""Command-line interface with friendly, actionable error messages."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .checker import check_segments, load_glossary, load_segments, summarize
from .report import write_csv, write_markdown, write_xlsx

_FORMATS = {"csv": "issues.csv", "md": "report.md", "xlsx": "issues.xlsx"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="chinese-qa-checker",
        description="Simplified Chinese localization QA pre-checker: numbers, "
                    "terminology, placeholders, punctuation, Traditional "
                    "characters, duplicates and more. Flags candidates for "
                    "human native review — it does not replace it.")
    p.add_argument("input", help="Bilingual file (.csv/.tsv/.json) with columns "
                                 "id, source_en, target_zh")
    p.add_argument("-g", "--glossary", help="Glossary CSV: source_term, "
                                            "approved_zh, forbidden_zh")
    p.add_argument("-o", "--out-dir", default="qa-output",
                   help="Output directory (default: qa-output)")
    p.add_argument("-f", "--formats", default="xlsx,csv,md",
                   help="Comma-separated output formats: xlsx,csv,md "
                        "(default: all three)")
    p.add_argument("--min-ratio", type=float, default=0.18,
                   help="Length check: minimum target/source character ratio")
    p.add_argument("--max-ratio", type=float, default=1.40,
                   help="Length check: maximum target/source character ratio")
    p.add_argument("--fail-on", choices=["critical", "major", "minor"],
                   help="Exit with code 1 if any issue at this severity or "
                        "higher is found (for CI)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: input file not found: {input_path}\n"
              "Check the path, or run with the bundled example:\n"
              "  chinese-qa-checker examples/sample_bilingual.csv "
              "-g examples/glossary.csv", file=sys.stderr)
        return 2
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    unknown = [f for f in formats if f not in _FORMATS]
    if unknown:
        print(f"Error: unknown format(s): {', '.join(unknown)}. "
              f"Choose from: {', '.join(_FORMATS)}", file=sys.stderr)
        return 2
    if not 0 < args.min_ratio < args.max_ratio:
        print("Error: --min-ratio must be positive and smaller than --max-ratio.",
              file=sys.stderr)
        return 2

    try:
        segments = load_segments(input_path)
    except (ValueError, UnicodeDecodeError) as exc:
        print(f"Error: could not read {input_path}: {exc}\n"
              "Expected UTF-8 CSV/TSV with header id,source_en,target_zh, "
              "or a JSON list of objects with those keys.", file=sys.stderr)
        return 2
    if not segments:
        print(f"Error: {input_path} contains no segments. "
              "Add at least one data row below the header.", file=sys.stderr)
        return 2

    glossary = []
    if args.glossary:
        glossary_path = Path(args.glossary)
        if not glossary_path.is_file():
            print(f"Error: glossary file not found: {glossary_path}",
                  file=sys.stderr)
            return 2
        try:
            glossary = load_glossary(glossary_path)
        except (ValueError, UnicodeDecodeError) as exc:
            print(f"Error: could not read glossary {glossary_path}: {exc}",
                  file=sys.stderr)
            return 2
        if not glossary:
            print("Warning: glossary contained no usable rows "
                  "(expected source_term,approved_zh[,forbidden_zh]); "
                  "terminology checks skipped.", file=sys.stderr)

    issues = check_segments(segments, glossary,
                            min_ratio=args.min_ratio, max_ratio=args.max_ratio)
    summary = summarize(segments, issues)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for fmt in formats:
        target = out_dir / _FORMATS[fmt]
        if fmt == "csv":
            write_csv(issues, target)
        elif fmt == "md":
            write_markdown(segments, issues, target, input_path.name)
        else:
            write_xlsx(segments, issues, target, input_path.name)
        written.append(str(target))

    sev = summary["by_severity"]
    print(f"Checked {summary['segments_checked']} segments: "
          f"{summary['total_issues']} issue(s) "
          f"(critical {sev['critical']}, major {sev['major']}, minor {sev['minor']}); "
          f"{summary['segments_clean']} clean.")
    for path in written:
        print(f"  wrote {path}")
    if summary["total_issues"]:
        print("Review the issue list, fix confirmed problems, then have a "
              "native speaker do the final read-through.")

    if args.fail_on:
        rank = {"critical": 0, "major": 1, "minor": 2}
        if any(rank[i.severity] <= rank[args.fail_on] for i in issues):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
