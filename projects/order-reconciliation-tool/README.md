# Order Reconciliation Tool

**Find the orders that were never paid, the payments that belong to no
order, and the amounts that don't agree — from two CSV exports, in one
command.**

Orders live in your store platform; money arrives through a payment
gateway, marketplace settlement or bank. At month-end someone eyeballs
hundreds of rows in two spreadsheets to answer: *did we actually get
paid for everything, and is any money unexplained?* This tool does that
check mechanically and produces the short list a human actually needs
to look at — everything else is proven matched, with the arithmetic
shown.

> **Honest labelling:** this is a self-built open-source tool. The
> bundled example data is **synthetic** (invented orders and payments
> designed to exercise every rule). It is **not a client case study**,
> and no real orders, payments or revenue are shown anywhere in this
> repository.

- **Zero third-party dependencies** — Python 3.10+ standard library
  only, including the Excel writer. Nothing to install, nothing phoning
  home; your financial exports never leave your machine.
- **Conservative matching** — an order counts as matched only when
  payments carrying its exact order id explain its amount. Look-alike
  payments (same amount, close date, similar id) are *suggested* for
  human confirmation, never auto-claimed: claiming the wrong payment
  would hide a genuinely missing one.
- **Money-safe** — all amounts are `Decimal`, duplicates are reported
  and excluded from totals instead of silently inflating revenue, and
  every status carries a plain-English note explaining itself.

## Quick start

```bash
git clone <this-repo> && cd order-reconciliation-tool

# Run the bundled synthetic example (no install needed):
PYTHONPATH=src python3 -m order_reconciliation \
    examples/orders.csv examples/payments.csv \
    --out-dir examples/output

# Your own exports:
PYTHONPATH=src python3 -m order_reconciliation \
    orders.csv payments.csv --out-dir reconciliation-output

# Or install it and use the console command:
pip install .
order-reconcile orders.csv payments.csv
```

Example output (synthetic data, verified by the test suite):

```text
Matched 9/13 orders (69.23%) | mismatches 2 | unmatched orders 2 |
unmatched payments 3 | duplicates 2 | suggestions 2 (needs human confirmation)
Order total 1,163.73 | received 1,181.85 | amount at risk 95.29
```

## What you get

Three files in the output directory:

| File | Contents |
| --- | --- |
| `reconciliation.xlsx` | Workbook with sheets: **Summary** (match rate, totals, amount at risk, per-channel breakdown), **Matched**, **Unmatched Orders**, **Unmatched Payments**, **Amount Mismatches**, **Duplicates**, **Suggested Matches** (plus **Invalid Rows** when a row couldn't be parsed). Money cells are real numbers, so Excel can sum them; headers are frozen and filterable. |
| `reconciliation-issues.csv` | One line per exception — partial payments, overpayments, unmatched orders/payments, duplicates, suggested matches, invalid rows — ready to paste into a sheet, ticket or task list. |
| `reconciliation-summary.md` | A short Markdown report: headline numbers, exception lists, suggested matches with reasons, per-channel table. |

**Amount at risk** = unmatched order total + absolute mismatch
differences: the money that needs a human decision. Unmatched
*payments* are reported separately, because adding them would
double-count suggested pairs (one unpaid order and its likely payment
are the same money seen from two sides).

## Input format

Two CSV files — an orders export and a payments/settlements export.
Only two columns are required in each: an order id and an amount.
Common header aliases are recognised automatically, so most exports
work untouched:

| Field | Recognised headers (examples) |
| --- | --- |
| `order_id` *(required)* | `order_id`, `Order ID`, `Order No`, `Order Reference`, `Reference`, `Name` (Shopify) |
| `amount` *(required)* | `amount`, `Total`, `Grand Total`, `Gross Amount`, `Net Amount`, `Settled Amount`, `Credit` |
| `date` | `date`, `Order Date`, `Created At`, `Settlement Date`, `Paid At` |
| `fee` | `fee`, `Commission`, `Processing Fee`, `Platform Fee` |
| `refund` | `refund`, `Refund Amount`, `Chargeback Amount` |
| `currency` | `currency`, `Currency Code` |
| `channel` | `channel`, `Source`, `Platform`, `Sales Channel` |
| `status` / `type` | `status`, `Payment Status`, `type`, `Transaction Type` |
| `payment_id` | `payment_id`, `Transaction ID`, `Charge ID`, `Payout ID` |
| `customer` | `customer`, `Buyer`, `Customer Email` |

Tolerant parsing throughout: UTF-8 with or without BOM, GB18030
(Chinese Excel exports) and Latin-1 are auto-detected; comma, semicolon,
tab and pipe delimiters are sniffed; amounts like `$1,234.56`,
`(12.00)` (negative) and `12.00 USD` parse correctly; blank spacer
lines are skipped; unparseable rows are reported in **Invalid Rows**
instead of crashing the run.

If your headers are unusual, map them explicitly with `--config`
(see [`examples/mapping.example.json`](examples/mapping.example.json)):

```json
{
  "orders":   {"order_id": "Order #", "amount": "Grand total"},
  "payments": {"order_id": "Ref",     "amount": "Money in", "fee": "Charges"}
}
```

The CLI prints exactly which columns it used for each file, so a wrong
guess is visible immediately rather than silently corrupting results.

## Matching rules

Payments are grouped by order id (case-insensitive, leading `#`
ignored) and each order is classified by the first rule that explains
it:

| Status | Meaning |
| --- | --- |
| `matched` | Payments sum to the order amount within tolerance (split/partial payments that add up count). |
| `matched_net_of_fees` | Payout is net of fees: payment + fee column = order amount. |
| `matched_with_refund` | Order was paid and partly refunded (refund payment row, or refund column already deducted from the settlement amount). |
| `matched_net_of_fees_and_refund` | Both of the above. |
| `partial_payment` | Paid less than the order; the note states the shortfall. Fees that don't explain the gap are called out. |
| `overpaid` | Paid more than the order amount. |
| `amount_mismatch` | Fully refunded/reversed with nothing retained, or a cancelled order that was nevertheless paid. |
| `currency_mismatch` | Order and payment currencies differ — amounts are never compared across currencies. |
| `unmatched` | No payment carries this order id. |
| `cancelled` | Cancelled order with no payment — not an exception, excluded from totals and match rate. |

Around that core:

- **Tolerance** is explicit: `--tolerance 0.01` by default, plus
  optional `--tolerance-pct 0.005` (0.5% of the order amount). The
  larger of the two applies.
- **Duplicates are never silently dropped.** A repeated order id, a
  repeated `payment_id`, or an exact duplicate payment row is listed
  on the **Duplicates** sheet and excluded from every total. Equal
  split payments with distinct payment ids are *not* duplicates.
- **Failed/pending payments** are excluded from received totals (they
  are not money yet), so an order paid only by a failed charge shows
  as unmatched instead of falsely matched.
- **Suggested matches**: an unmatched payment whose amount fits an
  unmatched order (within tolerance, or amount + fee = order), dated
  within `--date-window` days (default 7), scores higher when the ids
  look alike (edit distance ≤ 2, e.g. `ORD-1011` vs `ORD-101I`) or the
  payment has no order id at all. Suggestions appear on their own
  sheet with reasons and a 0–100 score, are **not** counted as matched,
  and both sides stay on the unmatched lists until a human confirms.
- **Exit codes** for automation: `0` ran fine, `1` bad input (missing
  file/column, with a message naming what was found), `2` exceptions
  exist when `--fail-on-exceptions` is passed — handy for a nightly
  cron/CI check that only alerts when something needs attention.

## The synthetic example, explained

[`examples/orders.csv`](examples/orders.csv) (15 rows) and
[`examples/payments.csv`](examples/payments.csv) (17 rows) are invented
data covering every rule: exact matches, a fee-netted payout
(`ORD-1004`: 86.11 + 2.89 fee = 89.00), split payments (`ORD-1005`),
a partial refund (`ORD-1007`), a partial payment (`ORD-1008`, short
49.00), an overpayment (`ORD-1009`, over 3.00), a duplicated order row
and a duplicated payment (`ORD-1010`, `ORD-1014`), a cancelled order
(`ORD-1012`), a tolerance match (`ORD-1013`, paid 60.01 on 60.00), two
suggested matches (blank-id payment for `ORD-1006`; typo id `ORD-101I`
for `ORD-1011`) and one payment with no order at all (`ORD-9999`).

Hand-checked results, asserted by the test suite: 9 of 13 non-cancelled
orders matched (69.23%); order total 1,163.73; matched order total
979.44; received total 1,181.85; fees 2.89; refunds 10.00; unmatched
orders 43.29; unmatched payments 120.29; amount at risk 95.29
(= 43.29 + 49.00 + 3.00). Generated outputs are committed under
[`examples/output/`](examples/output/) so you can inspect the workbook
without running anything.

## Library use

```python
from order_reconciliation import load_records, reconcile, Options
from decimal import Decimal

orders, order_errors, _ = load_records("orders.csv", source="orders")
payments, payment_errors, _ = load_records(
    "payments.csv", source="payments", allow_blank_order_id=True)
result = reconcile(orders, payments,
                   Options(tolerance=Decimal("0.01"), date_window_days=7),
                   row_errors=order_errors + payment_errors)
print(result.summary.match_rate, result.summary.amount_at_risk)
```

## Tests

40 tests (unittest, also pytest-compatible) cover exact/tolerance/
percentage matching, split payments, fee-netted payouts, refunds
(payment rows, refund column, full refund), partial/overpaid,
currency mismatch, cancelled orders, failed payments, all duplicate
kinds, suggestion scoring and date windows, header aliases, explicit
mapping, BOM/semicolon/GB18030 encodings, empty files, invalid rows,
amount/date parsing, the hand-checked example numbers, workbook
structure and CLI exit codes:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
# Ran 40 tests ... OK
```

## Limitations (honest)

- **CSV in, files out.** Live API connections to a store/gateway are an
  integration step on top of this engine, not included.
- **One currency per comparison.** Mixed-currency files are handled by
  flagging `currency_mismatch`; no FX conversion is attempted.
- **Refund/fee conventions vary by exporter.** The engine tries the
  common interpretations (fee netted from payout vs reported
  separately; refund as its own row vs already deducted) and states in
  the note which one explained the order — but if your exporter uses a
  different convention, check the notes on a known order first.
- **Ambiguous slash dates** (`03/04/2026`) are read day-first. ISO
  dates are unambiguous and preferred; dates only affect suggestions,
  never exact matching.
- Suggestions are a shortlist for a human, not proof. Confirm in the
  source system before treating a payment as paying an order.

## License

MIT — see [LICENSE](LICENSE).
