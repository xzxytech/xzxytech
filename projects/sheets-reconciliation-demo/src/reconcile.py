"""Order-to-payment reconciliation for spreadsheet workflows.

Self-built demo with synthetic data. The core logic is deliberately
spreadsheet-shaped: rows in (CSV export from Google Sheets / Excel),
rows out (exception list + dashboard summary) that can be pasted back
into a sheet. No network, no paid dependencies.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Row:
    order_id: str
    date: str
    channel: str
    amount: float


@dataclass
class Exception_:
    order_id: str
    status: str  # matched | amount_mismatch | missing_payment | unexpected_payment | duplicate
    detail: str
    order_amount: float | None = None
    payment_amount: float | None = None


def load_rows(path: str | Path) -> list[Row]:
    rows: list[Row] = []
    with open(path, newline="", encoding="utf-8") as f:
        for rec in csv.DictReader(f):
            rows.append(Row(
                order_id=rec["order_id"].strip(),
                date=rec["date"].strip(),
                channel=rec.get("channel", "").strip(),
                amount=round(float(rec["amount"]), 2),
            ))
    return rows


def dedupe(rows: list[Row]) -> tuple[dict[str, Row], list[Exception_]]:
    """First occurrence wins; later duplicates become exceptions, never silently dropped."""
    kept: dict[str, Row] = {}
    dupes: list[Exception_] = []
    for r in rows:
        if r.order_id in kept:
            dupes.append(Exception_(r.order_id, "duplicate",
                                    f"duplicate row ignored (amount {r.amount:.2f})",
                                    order_amount=r.amount))
        else:
            kept[r.order_id] = r
    return kept, dupes


def reconcile(orders: list[Row], payments: list[Row],
              tolerance: float = 0.01) -> list[Exception_]:
    order_map, order_dupes = dedupe(orders)
    pay_map, pay_dupes = dedupe(payments)
    results: list[Exception_] = []
    for oid in sorted(set(order_map) | set(pay_map)):
        o, p = order_map.get(oid), pay_map.get(oid)
        if o and p:
            diff = round(p.amount - o.amount, 2)
            if abs(diff) <= tolerance:
                results.append(Exception_(oid, "matched", "amounts agree", o.amount, p.amount))
            else:
                results.append(Exception_(oid, "amount_mismatch",
                                          f"paid {diff:+.2f} vs order", o.amount, p.amount))
        elif o:
            results.append(Exception_(oid, "missing_payment", "order has no payment", o.amount, None))
        else:
            results.append(Exception_(oid, "unexpected_payment", "payment has no order", None, p.amount))
    return results + order_dupes + pay_dupes


def dashboard(orders: list[Row], results: list[Exception_]) -> dict:
    order_map, _ = dedupe(orders)
    counts = Counter(r.status for r in results)
    by_channel: dict[str, dict] = defaultdict(lambda: {"orders": 0, "revenue": 0.0, "exceptions": 0})
    for o in order_map.values():
        by_channel[o.channel]["orders"] += 1
        by_channel[o.channel]["revenue"] = round(by_channel[o.channel]["revenue"] + o.amount, 2)
    status_by_id = {r.order_id: r.status for r in results if r.status != "duplicate"}
    for oid, o in order_map.items():
        if status_by_id.get(oid) != "matched":
            by_channel[o.channel]["exceptions"] += 1
    total = len(order_map)
    matched = counts.get("matched", 0)
    return {
        "total_orders": total,
        "matched": matched,
        "match_rate": round(matched / total, 4) if total else 0.0,
        "status_counts": dict(sorted(counts.items())),
        "by_channel": {k: by_channel[k] for k in sorted(by_channel)},
        "revenue_total": round(sum(o.amount for o in order_map.values()), 2),
        "exception_amount_at_risk": round(sum(
            abs((r.order_amount or 0) - (r.payment_amount or 0))
            for r in results if r.status in ("amount_mismatch", "missing_payment")), 2),
    }


def run(orders_csv: str | Path, payments_csv: str | Path) -> dict:
    orders, payments = load_rows(orders_csv), load_rows(payments_csv)
    results = reconcile(orders, payments)
    return {"dashboard": dashboard(orders, results),
            "exceptions": [asdict(r) for r in results if r.status != "matched"]}


if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent / "data"
    print(json.dumps(run(base / "orders.csv", base / "payments.csv"),
                     ensure_ascii=False, indent=2))
