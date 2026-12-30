# Reconciliation summary

- Orders file: `orders.csv` (15 rows)
- Payments file: `payments.csv` (17 rows)
- Tolerance: 0.01 absolute; suggestion date window: 7 days

## Headline

- **Matched 9 of 13 non-cancelled orders (69.23%)**
- Order total 1,163.73; matched order total 979.44
- Received total 1,181.85 (fees reported 2.89, refunds 10.00)
- **Amount at risk 95.29** = unmatched orders 43.29 + mismatch differences 52.00
- Unmatched payments total 120.29 (reported separately; adding it to amount at risk would double-count suggested pairs)

## Exceptions needing a human

- Amount mismatches: 2
- Unmatched orders: 2
- Unmatched payments: 3
- Duplicate rows excluded from totals: 2
- Invalid rows skipped: 0
- Suggested matches (**needs human confirmation, never auto-claimed**): 2

### Amount mismatches

- `ORD-1008` partial_payment: paid 50.00 of 99.00; short by 49.00
- `ORD-1009` overpaid: paid 45.00 against an order of 42.00; over by 3.00

### Unmatched orders

- `ORD-1006` 15.99 — no payment carries this order_id
- `ORD-1011` 27.30 — no payment carries this order_id

### Unmatched payments

- `(no order_id)` 15.99
- `ORD-101I` 27.30
- `ORD-9999` 77.00

### Suggested matches — confirm manually

- Order `ORD-1011` (27.30) ← payment `ORD-101I` (27.30), score 92: amount matches within tolerance; dates 1 day(s) apart (window 7); order ids look alike ('ORD-1011' vs 'ORD-101I', edit distance 1)
- Order `ORD-1006` (15.99) ← payment `(blank)` (15.99), score 79: amount matches within tolerance; dates 2 day(s) apart (window 7); payment has no order_id

## By channel

| Channel | Orders | Matched | Order total |
| --- | ---: | ---: | ---: |
| amazon | 5 | 3 | 572.55 |
| ebay | 2 | 0 | 57.99 |
| shopify | 7 | 6 | 533.19 |

Suggested matches are **not** counted as matched. Confirm each one in the source system before treating the payment as paying that order.
