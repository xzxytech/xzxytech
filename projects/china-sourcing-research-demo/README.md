# China Sourcing Research Demo — Shenzhen / Guangzhou Trip Shortlist

> Self-built demo with synthetic suppliers. No real supplier is named
> or recommended. It shows how I turn a category list into a ranked
> visit shortlist and a day-by-day itinerary before a buying trip.

## The problem

A buyer flying in for a few days cannot visit every stall in
Huaqiangbei, Guangzhou's wholesale districts, and beyond. Desktop
research has to answer: which markets fit each category, what MOQ /
price band / lead time to expect, and which suppliers are worth the
limited visiting hours — with risks flagged before arrival, not after.

## What's inside

- `samples/suppliers.csv` — 8 synthetic suppliers across 3 categories:
  market, city, MOQ, reference price band (CNY), lead time, risk note.
- `samples/itinerary.md` — 3-day sample itinerary structure.
- `src/score.py` — visit-priority scoring (price vs category median,
  MOQ, lead time, city) with priority / if-time / skip labels.

## Run it

```bash
python3 src/score.py            # ranked shortlist on synthetic data
python3 tests/run_tests.py      # 9 tests, zero dependencies
```

## Real demo output (synthetic data, 8 suppliers)

```text
supplier                   category         city        MOQ  mid CNY  lead  score  visit
Supplier E (synthetic)     LED strips       Shenzhen    100    11.75    7d   97.4  priority
Supplier D (synthetic)     LED strips       Zhongshan   200    10.25   12d   65.0  if time
Supplier G (synthetic)     kitchen gadgets  Shenzhen    100     6.75    9d   86.4  priority
Supplier H (synthetic)     kitchen gadgets  Guangzhou   200     5.80   11d   82.0  priority
Supplier F (synthetic)     kitchen gadgets  Yiwu        300     5.75   15d   55.0  if time
Supplier A (synthetic)     phone cases      Shenzhen    100     4.10    7d  100.0  priority
Supplier C (synthetic)     phone cases      Shenzhen     50     4.70    5d   94.9  priority
Supplier B (synthetic)     phone cases      Shenzhen    500     3.35   10d   72.0  if time

Desktop triage only: scores do not verify factory capacity or QC.
```

## Adapting to a real project

1. Buyer confirms priority categories, target price, and trip dates.
2. Research fills the table from listings and market knowledge, with a
   source and date per row; unverified fields are marked as such.
3. Scoring ranks visits; itinerary groups them by market and city.
4. On site, same-day quotes replace reference bands in the table.

## Limitations (honest)

- **Desktop research cannot verify factory production capacity,
  in-line quality control, or financial stability.** Neither can a
  market-stall visit. That takes a factory audit, third-party
  inspection, or a small trial order — this demo does not claim it.
- Reference prices move with materials and season; treat bands as
  negotiation anchors, not quotes.
- Scores weight what desktop data can see. A low score can still hide
  a good factory; a high score is a visit priority, not a guarantee.

## Tests

9 tests: parsing, midpoint math, each scoring factor, bounds/labels,
sorting, and end-to-end coverage per category.
