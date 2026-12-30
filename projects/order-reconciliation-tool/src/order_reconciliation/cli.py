"""Command-line interface: one command, three output files."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .core import Options, reconcile
from .csv_io import ColumnMappingError, load_records
from .report import write_outputs


def _decimal(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="order-reconcile",
        description="Reconcile an orders CSV against a payments / "
                    "settlements CSV. Writes an Excel workbook "
                    "(Summary, Matched, Unmatched Orders, Unmatched "
                    "Payments, Amount Mismatches, Duplicates, Suggested "
                    "Matches), a CSV issue list and a Markdown summary.")
    parser.add_argument("orders", help="orders CSV export")
    parser.add_argument("payments", help="payments / settlements CSV export")
    parser.add_argument("--out-dir", default="reconciliation-output",
                        help="output directory (default: %(default)s)")
    parser.add_argument("--tolerance", type=_decimal,
                        default=Decimal("0.01"),
                        help="absolute amount tolerance (default: 0.01)")
    parser.add_argument("--tolerance-pct", type=_decimal, default=Decimal("0"),
                        help="tolerance as a fraction of the order amount, "
                             "e.g. 0.005 for 0.5%% (default: 0)")
    parser.add_argument("--date-window", type=int, default=7,
                        help="days either side for suggested matches "
                             "(default: 7)")
    parser.add_argument("--config",
                        help="JSON column-mapping file, e.g. "
                             '{"orders": {"order_id": "Order #", '
                             '"amount": "Grand total"}, "payments": {...}}')
    parser.add_argument("--encoding", default="auto",
                        help="CSV encoding (default: auto — UTF-8/BOM, "
                             "then GB18030, then Latin-1)")
    parser.add_argument("--fail-on-exceptions", action="store_true",
                        help="exit 2 when exceptions exist (for CI/cron)")
    return parser


def _load_config(path: str | None) -> dict[str, dict[str, str]]:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("config must be a JSON object like "
                         '{"orders": {...}, "payments": {...}}')
    config: dict[str, dict[str, str]] = {}
    for source in ("orders", "payments"):
        section = data.get(source, {})
        if not isinstance(section, dict):
            raise ValueError(f"config section {source!r} must be an object")
        config[source] = {str(k): str(v) for k, v in section.items()}
    return config


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = _load_config(args.config)
        orders, order_errors, order_map = load_records(
            args.orders, source="orders",
            overrides=config.get("orders"), encoding=args.encoding)
        payments, payment_errors, payment_map = load_records(
            args.payments, source="payments",
            overrides=config.get("payments"), encoding=args.encoding,
            allow_blank_order_id=True)
    except FileNotFoundError as exc:
        print(f"error: file not found: {exc.filename}", file=sys.stderr)
        return 1
    except (ColumnMappingError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    options = Options(tolerance=args.tolerance,
                      tolerance_pct=args.tolerance_pct,
                      date_window_days=args.date_window)
    result = reconcile(orders, payments, options,
                       row_errors=order_errors + payment_errors)
    paths = write_outputs(result, options, args.out_dir,
                          orders_name=Path(args.orders).name,
                          payments_name=Path(args.payments).name)
    s = result.summary
    print(f"Orders columns used:   {order_map}")
    print(f"Payments columns used: {payment_map}")
    print(f"Matched {s.matched_orders}/{s.active_orders} orders "
          f"({s.match_rate * 100:.2f}%) | mismatches {s.mismatch_orders} | "
          f"unmatched orders {s.unmatched_orders} | unmatched payments "
          f"{s.unmatched_payments} | duplicates {s.duplicate_rows} | "
          f"suggestions {s.suggested_matches} (needs human confirmation)")
    print(f"Order total {s.order_total:,.2f} | received "
          f"{s.received_total:,.2f} | amount at risk "
          f"{s.amount_at_risk:,.2f}")
    for label, path in paths.items():
        print(f"  {label}: {path}")
    exceptions = (s.mismatch_orders + s.unmatched_orders
                  + s.unmatched_payments + s.duplicate_rows + s.invalid_rows)
    if args.fail_on_exceptions and exceptions:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
