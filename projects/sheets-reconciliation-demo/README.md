# Sheets Reconciliation Demo — Orders vs Payments

> Self-built demo with synthetic data. Not client work; no real orders,
> payments, or revenue are shown. It demonstrates the reconciliation
> logic I would wire into a client's Google Sheets / Excel workflow.

## The problem

Orders live in one sheet, payments in another. At month-end someone
eyeballs hundreds of rows to find: orders never paid, payments with no
order, amounts that don't agree, and duplicated rows from a double
export. This demo automates that check and produces two outputs a
sheet owner actually uses: an **exception list** (only rows needing a
human) and a **dashboard summary** (match rate, revenue and exceptions
by channel, amount at risk).

## How it works

```mermaid
flowchart LR
    A[Orders CSV<br/>Sheets/Excel export] --> C[Dedupe<br/>first row wins,<br/>duplicates reported]
    B[Payments CSV] --> C
    C --> D{Match by order_id<br/>tolerance 0.01}
    D -->|agree| E[matched]
    D -->|differ| F[amount_mismatch]
    D -->|no payment| G[missing_payment]
    D -->|no order| H[unexpected_payment]
    E --> I[Dashboard summary]
    F --> J[Exception list]
    G --> J
    H --> J
```

Design choices that matter in real sheets:

- **Duplicates are reported, never silently dropped.** A double-exported
  row shows up as a `duplicate` exception instead of inflating revenue.
- **Tolerance is explicit** (default 0.01) so rounding/fees don't flood
  the exception list; widen it per channel if fees are netted.
- **Signed differences** (`paid -1.50 vs order`) tell you whether you
  were underpaid (fee? partial refund?) or overpaid.
- **Amount at risk** sums mismatches + missing payments, so the owner
  sees the money value of the exception list, not just a row count.

## Run it

```bash
python3 src/reconcile.py        # demo on synthetic data in data/
python3 tests/run_tests.py      # 10 tests, zero dependencies
```

## Real demo output (synthetic data, 11 orders / 11 payments)

```text
total_orders: 11   matched: 9   match_rate: 81.82%
revenue_total: 903.73   exception_amount_at_risk: 17.49
by_channel: shopify 5 orders / 1 exception · amazon 4 / 0 · ebay 2 / 1

Exceptions found:
- ORD-1002 amount_mismatch    paid -1.50 vs order (120.00 -> 118.50)
- ORD-1006 missing_payment    order 15.99 has no payment
- ORD-9999 unexpected_payment payment 77.00 has no order
- ORD-1010 duplicate          duplicate row ignored (150.00)
```

## Adapting to a real sheet

1. Export orders/payments tabs to CSV (or read via Sheets API with the
   client's own credentials — never shared passwords).
2. Map columns to `order_id / date / channel / amount`; add fee and
   currency columns if payments are net of fees or multi-currency.
3. Write the exception list back to a new tab; keep source tabs untouched.
4. Schedule daily; alert only when new exceptions appear.

## Limitations (honest)

- CSV in/out in this demo; live Sheets API wiring is an integration step,
  not shown here.
- Single currency, no fee/partial-refund splitting, exact `order_id`
  matching only (no fuzzy matching on amount+date yet).
- Dashboard is summary data, not a chart UI; it feeds a Sheets chart tab.

## Tests

10 tests cover exact match, tolerance boundary, signed mismatch,
missing/unexpected payments, duplicate handling, dashboard math, and
the end-to-end synthetic dataset. All passing.
