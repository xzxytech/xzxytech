# Market Research Demo — Competitor & Price-Band Snapshot

> Self-built demo with invented brands. No real competitor is named.
> It shows the structure of a market snapshot: competitor table →
> price bands → feature coverage → positioning gaps worth testing.

## The problem

Sellers price and position by gut feel, then discover the market
already has fifteen near-identical offers at their price point. A
structured snapshot makes the crowded bands and the empty ones
visible before money is spent on stock or ads.

## What's inside

- `samples/competitors.csv` — 8 synthetic competitors: price, rating,
  review count, shipping days, subscription, free returns.
- `src/analyze.py` — price-band split, feature coverage, gap rules.

## Run it

```bash
python3 src/analyze.py          # snapshot on synthetic data
python3 tests/run_tests.py      # 8 tests, zero dependencies
```

## Real demo output (synthetic data, 8 competitors)

```text
competitors: 8   median price: $26.24   median rating: 4.45
budget   n=2  price $14.99-$19.99  avg rating 4.05  total reviews 23500
mid      n=4  price $21.99-$29.99  avg rating 4.40  total reviews 9840
premium  n=2  price $34.99-$44.99  avg rating 4.75  total reviews 1680
subscription: 5/8 competitors offer it
free_returns: 6/8 competitors offer it
positioning gaps:
- no budget offer ships in <=3 days
- 1 subscription offer(s) lack free returns
```

Reading it: review volume concentrates in budget (hard to out-rank
head-on), ratings rise with price, and fast shipping at a budget
price is unoccupied in this synthetic set — the kind of gap a real
report would flag for validation, not assume.

## Adapting to a real project

1. Define the exact comparison set (same use case, same channel).
2. Collect rows with source URL + date per competitor; prices and
   ratings move, so undated rows are marked stale.
3. Run bands/coverage/gaps; separate observed facts from inferences.
4. End with 2-3 testable positioning options and what evidence would
   kill each one.

## Limitations (honest)

- A snapshot is not demand proof. An empty gap can mean "nobody
  wants it" as easily as "opportunity"; validation is a separate step.
- Public listings hide ad spend, conversion, and true sales volume;
  review counts are a proxy, labeled as such.
- Gap rules here are deliberately simple and readable; a real report
  tunes them to the category instead of reusing thresholds blindly.

## Tests

8 tests: parsing, band partition/edges, coverage counts, gap rules
(found and covered cases), median sanity, end-to-end run.
