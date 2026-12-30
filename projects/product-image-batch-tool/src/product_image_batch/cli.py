"""Command-line interface: one command standardizes a whole folder."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import DEFAULT_CANVAS, parse_size, process_folder, write_reports


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="product-image-batch",
        description=(
            "Batch-standardize product photos for marketplace listings: "
            "fixed canvas (default 2000x2000), white padding, transparency "
            "flattened onto white, sRGB conversion, JPEG quality / file-size "
            "budget, SKU renaming, before/after sheets, CSV+JSON report. "
            "Note: no AI background removal — existing backgrounds are kept "
            "and flagged in the report, never removed."
        ),
    )
    p.add_argument("input", help="folder containing product images (jpg/png/webp)")
    p.add_argument("output", help="output folder (created if missing)")
    p.add_argument("--size", default=f"{DEFAULT_CANVAS[0]}x{DEFAULT_CANVAS[1]}",
                   help="canvas size WxH (default 2000x2000)")
    p.add_argument("--mode", choices=["pad", "crop"], default="pad",
                   help="pad = white borders, subject never cropped (default); "
                        "crop = fill frame, centre-crop overflow")
    p.add_argument("--format", choices=["jpg", "png", "webp"], default="jpg",
                   help="output format (default jpg)")
    p.add_argument("--quality", type=int, default=88,
                   help="JPEG/WebP quality 1-100 (default 88)")
    p.add_argument("--max-kb", type=int, default=None,
                   help="per-file size cap in KB; quality is lowered first, "
                        "then dimensions if still over")
    p.add_argument("--sku-prefix", default=None,
                   help="rename outputs as PREFIX-001, PREFIX-002, ...")
    p.add_argument("--start", type=int, default=1, help="first SKU number (default 1)")
    p.add_argument("--digits", type=int, default=3, help="SKU number width (default 3)")
    p.add_argument("--recursive", action="store_true", help="scan subfolders too")
    p.add_argument("--no-comparisons", action="store_true",
                   help="skip before/after comparison sheets")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        canvas = parse_size(args.size)
        results = process_folder(
            Path(args.input),
            Path(args.output),
            canvas=canvas,
            mode=args.mode,
            fmt=args.format,
            quality=args.quality,
            max_kb=args.max_kb,
            sku_prefix=args.sku_prefix,
            start_index=args.start,
            digits=args.digits,
            comparisons=not args.no_comparisons,
            recursive=args.recursive,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    csv_path, json_path = write_reports(results, Path(args.output))
    ok = [r for r in results if r.status == "ok"]
    skipped = [r for r in results if r.status == "skipped"]
    warned = [r for r in ok if r.warnings]
    for r in ok:
        print(f"OK      {Path(r.source).name} -> {Path(r.output).name} "
              f"{r.original_width}x{r.original_height} -> {r.new_width}x{r.new_height} "
              f"({r.original_bytes // 1024}KB -> {r.new_bytes // 1024}KB)"
              + (f"  [{len(r.warnings)} warning(s)]" if r.warnings else ""))
    for r in skipped:
        print(f"SKIPPED {Path(r.source).name}: {r.error}")
    print(f"\nDone: {len(ok)} processed, {len(skipped)} skipped, "
          f"{len(warned)} with warnings.")
    print(f"Report: {csv_path}")
    print(f"Report: {json_path}")
    return 0 if ok or not results else 1


if __name__ == "__main__":
    raise SystemExit(main())
