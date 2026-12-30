"""Turn a reconciliation result into Excel, CSV and Markdown outputs."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from .core import Options, OrderResult, Result
from .xlsx_writer import write_workbook

ORDER_HEADERS = ["order_id", "status", "order_date", "channel", "currency",
                 "order_amount", "gross_paid", "refunds", "fees",
                 "net_received", "difference", "payment_rows", "note"]
PAYMENT_HEADERS = ["order_id", "payment_id", "date", "channel", "currency",
                   "amount", "fee", "refund", "status", "type", "note"]
ISSUE_HEADERS = ["issue_type", "order_id", "order_amount", "payment_amount",
                 "difference", "detail"]


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def _order_row(result: OrderResult) -> list[object]:
    order = result.order
    return [order.order_id, result.status,
            order.date.isoformat() if order.date else order.date_raw,
            order.channel, order.currency, order.amount, result.gross_paid,
            result.refunds, result.fees, result.net_received,
            result.difference, len(result.payments), result.note]


def _summary_rows(result: Result, options: Options) -> list[list[object]]:
    s = result.summary
    rows: list[list[object]] = [
        ["Orders read (rows)", s.order_rows],
        ["Payments read (rows)", s.payment_rows],
        ["Primary orders (duplicates excluded)", s.primary_orders],
        ["Cancelled orders (no payment, not an exception)",
         s.cancelled_orders],
        ["Matched orders", s.matched_orders],
        ["Match rate (of non-cancelled orders)",
         f"{s.match_rate * 100:.2f}%"],
        ["Amount mismatches (partial / overpaid / other)",
         s.mismatch_orders],
        ["Unmatched orders (no payment found)", s.unmatched_orders],
        ["Unmatched payments (no order found)", s.unmatched_payments],
        ["Duplicate rows excluded", s.duplicate_rows],
        ["Invalid rows skipped", s.invalid_rows],
        ["Suggested matches (NEEDS HUMAN CONFIRMATION — not claimed)",
         s.suggested_matches],
        ["Order total (non-cancelled)", s.order_total],
        ["Matched order total", s.matched_order_total],
        ["Received total (all non-duplicate payments, net of refund rows)",
         s.received_total],
        ["Fees total (as reported in payments file)", s.fees_total],
        ["Refunds total", s.refunds_total],
        ["Unmatched order total", s.unmatched_order_total],
        ["Unmatched payment total", s.unmatched_payment_total],
        ["Mismatch difference total (absolute)",
         s.mismatch_difference_total],
        ["Amount at risk (unmatched orders + mismatch differences)",
         s.amount_at_risk],
        ["Tolerance (absolute)", options.tolerance],
        ["Tolerance (percent of order)",
         f"{options.tolerance_pct * 100:.4g}%"],
        ["Suggestion date window (days)", options.date_window_days],
    ]
    for channel in sorted(s.by_channel):
        bucket = s.by_channel[channel]
        rows.append([f"Channel: {channel}",
                     f"{bucket['matched']}/{bucket['orders']} orders "
                     f"matched; order total {_money(bucket['order_total'])}"])
    return rows


def build_sheets(result: Result, options: Options,
                 ) -> list[tuple[str, list[str], list[list[object]]]]:
    suggestion_by_payment = {id(s.payment): s for s in result.suggestions}
    unmatched_payment_rows: list[list[object]] = []
    for payment in result.unmatched_payments:
        suggestion = suggestion_by_payment.get(id(payment))
        note = ("no order carries this order_id" if payment.order_id
                else "payment has no order_id")
        if suggestion:
            note += (f"; SUGGESTED match for order "
                     f"{suggestion.order.order_id} (score "
                     f"{suggestion.score}) — confirm manually, "
                     "not auto-claimed")
        unmatched_payment_rows.append([
            payment.order_id, payment.payment_id,
            payment.date.isoformat() if payment.date else payment.date_raw,
            payment.channel, payment.currency, payment.amount, payment.fee,
            payment.refund, payment.status, payment.type, note])

    duplicate_rows = [[
        dup.source, dup.record.order_id, dup.record.payment_id,
        dup.record.row_number, dup.kept_row, dup.record.amount,
        dup.record.date.isoformat() if dup.record.date
        else dup.record.date_raw, "duplicate", dup.reason,
    ] for dup in result.duplicates]

    suggestion_rows = [[
        s.order.order_id, s.payment.order_id or "(blank)",
        s.payment.payment_id, s.order.amount, s.payment.amount,
        s.order.date.isoformat() if s.order.date else s.order.date_raw,
        s.payment.date.isoformat() if s.payment.date
        else s.payment.date_raw,
        s.score, "suggested_match_needs_review",
        "; ".join(s.reasons) + ". NOT auto-claimed: confirm before "
        "treating this payment as paying this order.",
    ] for s in result.suggestions]

    sheets: list[tuple[str, list[str], list[list[object]]]] = [
        ("Summary", ["metric", "value"], _summary_rows(result, options)),
        ("Matched", ORDER_HEADERS,
         [_order_row(r) for r in result.matched]),
        ("Unmatched Orders", ORDER_HEADERS,
         [_order_row(r) for r in result.unmatched_orders]),
        ("Unmatched Payments", PAYMENT_HEADERS, unmatched_payment_rows),
        ("Amount Mismatches", ORDER_HEADERS,
         [_order_row(r) for r in result.mismatches]),
        ("Duplicates",
         ["source", "order_id", "payment_id", "duplicate_row", "kept_row",
          "amount", "date", "status", "reason"],
         duplicate_rows),
        ("Suggested Matches",
         ["order_id", "payment_order_id", "payment_id", "order_amount",
          "payment_amount", "order_date", "payment_date", "score",
          "status", "reasons"],
         suggestion_rows),
    ]
    if result.row_errors:
        sheets.append(("Invalid Rows",
                       ["source", "row_number", "status", "reason",
                        "raw_row"],
                       [[e.source, e.row_number, "invalid_row", e.reason,
                         e.raw] for e in result.row_errors]))
    return sheets


def issue_rows(result: Result) -> list[dict[str, object]]:
    """Every row a human still needs to look at, one CSV line each."""
    issues: list[dict[str, object]] = []
    for r in result.mismatches + result.unmatched_orders:
        issues.append({
            "issue_type": r.status, "order_id": r.order.order_id,
            "order_amount": r.order.amount,
            "payment_amount": r.net_received if r.payments else "",
            "difference": r.difference, "detail": r.note})
    suggested = {id(s.payment): s for s in result.suggestions}
    for payment in result.unmatched_payments:
        suggestion = suggested.get(id(payment))
        detail = "payment has no matching order"
        if suggestion:
            detail += (f"; suggested for order "
                       f"{suggestion.order.order_id} (score "
                       f"{suggestion.score}) — needs human confirmation")
        issues.append({
            "issue_type": "unmatched_payment",
            "order_id": payment.order_id, "order_amount": "",
            "payment_amount": payment.amount, "difference": "",
            "detail": detail})
    for dup in result.duplicates:
        issues.append({
            "issue_type": f"duplicate_{dup.source[:-1]}",
            "order_id": dup.record.order_id, "order_amount": "",
            "payment_amount": dup.record.amount, "difference": "",
            "detail": dup.reason})
    for suggestion in result.suggestions:
        issues.append({
            "issue_type": "suggested_match_needs_review",
            "order_id": suggestion.order.order_id,
            "order_amount": suggestion.order.amount,
            "payment_amount": suggestion.payment.amount,
            "difference": suggestion.payment.amount - suggestion.order.amount,
            "detail": "; ".join(suggestion.reasons)
                      + ". Not auto-claimed."})
    for error in result.row_errors:
        issues.append({
            "issue_type": "invalid_row", "order_id": "",
            "order_amount": "", "payment_amount": "", "difference": "",
            "detail": f"{error.source} row {error.row_number}: "
                      f"{error.reason}"})
    return issues


def markdown_summary(result: Result, options: Options, *,
                     orders_name: str, payments_name: str) -> str:
    s = result.summary
    lines = [
        "# Reconciliation summary",
        "",
        f"- Orders file: `{orders_name}` ({s.order_rows} rows)",
        f"- Payments file: `{payments_name}` ({s.payment_rows} rows)",
        f"- Tolerance: {_money(options.tolerance)} absolute"
        + (f" / {options.tolerance_pct * 100:.4g}% of order amount"
           if options.tolerance_pct else "")
        + f"; suggestion date window: {options.date_window_days} days",
        "",
        "## Headline",
        "",
        f"- **Matched {s.matched_orders} of {s.active_orders} "
        f"non-cancelled orders ({s.match_rate * 100:.2f}%)**",
        f"- Order total {_money(s.order_total)}; matched order total "
        f"{_money(s.matched_order_total)}",
        f"- Received total {_money(s.received_total)} "
        f"(fees reported {_money(s.fees_total)}, refunds "
        f"{_money(s.refunds_total)})",
        f"- **Amount at risk {_money(s.amount_at_risk)}** = unmatched "
        f"orders {_money(s.unmatched_order_total)} + mismatch "
        f"differences {_money(s.mismatch_difference_total)}",
        f"- Unmatched payments total {_money(s.unmatched_payment_total)} "
        "(reported separately; adding it to amount at risk would "
        "double-count suggested pairs)",
        "",
        "## Exceptions needing a human",
        "",
        f"- Amount mismatches: {s.mismatch_orders}",
        f"- Unmatched orders: {s.unmatched_orders}",
        f"- Unmatched payments: {s.unmatched_payments}",
        f"- Duplicate rows excluded from totals: {s.duplicate_rows}",
        f"- Invalid rows skipped: {s.invalid_rows}",
        f"- Suggested matches (**needs human confirmation, never "
        f"auto-claimed**): {s.suggested_matches}",
    ]
    if result.mismatches:
        lines += ["", "### Amount mismatches", ""]
        for r in result.mismatches:
            lines.append(f"- `{r.order.order_id}` {r.status}: {r.note}")
    if result.unmatched_orders:
        lines += ["", "### Unmatched orders", ""]
        for r in result.unmatched_orders:
            lines.append(f"- `{r.order.order_id}` "
                         f"{_money(r.order.amount)} — {r.note}")
    if result.unmatched_payments:
        lines += ["", "### Unmatched payments", ""]
        for p in result.unmatched_payments:
            label = p.order_id or "(no order_id)"
            lines.append(f"- `{label}` {_money(p.amount)}")
    if result.suggestions:
        lines += ["", "### Suggested matches — confirm manually", ""]
        for sug in result.suggestions:
            lines.append(
                f"- Order `{sug.order.order_id}` "
                f"({_money(sug.order.amount)}) ← payment "
                f"`{sug.payment.order_id or '(blank)'}` "
                f"({_money(sug.payment.amount)}), score {sug.score}: "
                + "; ".join(sug.reasons))
    if s.by_channel:
        lines += ["", "## By channel", "",
                  "| Channel | Orders | Matched | Order total |",
                  "| --- | ---: | ---: | ---: |"]
        for channel in sorted(s.by_channel):
            bucket = s.by_channel[channel]
            lines.append(f"| {channel} | {bucket['orders']} | "
                         f"{bucket['matched']} | "
                         f"{_money(bucket['order_total'])} |")
    lines += ["",
              "Suggested matches are **not** counted as matched. Confirm "
              "each one in the source system before treating the payment "
              "as paying that order.", ""]
    return "\n".join(lines)


def write_outputs(result: Result, options: Options, out_dir: str | Path,
                  *, orders_name: str, payments_name: str,
                  stem: str = "reconciliation") -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "excel": out / f"{stem}.xlsx",
        "issues_csv": out / f"{stem}-issues.csv",
        "summary_md": out / f"{stem}-summary.md",
    }
    write_workbook(paths["excel"], build_sheets(result, options))
    with open(paths["issues_csv"], "w", newline="",
              encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ISSUE_HEADERS)
        writer.writeheader()
        writer.writerows(issue_rows(result))
    paths["summary_md"].write_text(
        markdown_summary(result, options, orders_name=orders_name,
                         payments_name=payments_name),
        encoding="utf-8")
    return paths
