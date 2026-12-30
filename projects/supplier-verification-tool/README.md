# China Supplier Verification Report Generator

**Turn scattered 1688 / Alibaba supplier research into a buyer-ready due-diligence report — comparison table, three-name consistency check, and red / yellow / green risk scoring with a reason for every point deducted.**

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-13%20passing-brightgreen)
![Dependencies](https://img.shields.io/badge/core-stdlib%20only-lightgrey)

Sourcing from China usually fails in the spreadsheet, not the factory: quotes
compared on different specs, a shop name that doesn't match the business
licence, a bank beneficiary who turns out to be a private individual, a price
40% below everyone else's. This tool takes the supplier data a researcher has
already collected (registry extract, shop page, supplier replies) and produces
the deliverable buyers actually ask for:

1. **Excel workbook** — cover + recommendation, side-by-side comparison,
   three-name check, risk register, open questions, raw input audit trail,
   and the full published scoring rules. Print-ready, colour-banded.
2. **English report (Markdown + standalone HTML)** — executive summary,
   comparison table, and per supplier: *confirmed facts* kept separate from
   *assumptions / supplier-claimed* data, every risk finding with its reason,
   and the open questions to close before payment.

> **Desktop verification only — not a factory audit.** The tool scores data
> you recorded; it does not scrape platforms, visit factories, test products,
> or guarantee legitimacy. That boundary is printed in every report it makes.


## Quick start (one command)

```bash
git clone <this-repo> && cd supplier-verification-tool
pip install openpyxl   # only needed for the .xlsx workbook; core is stdlib-only
python -m supplier_verification examples/suppliers.synthetic.json --out-dir examples --reference-year 2026
```

Output:

```text
Compared 4 supplier(s) for: Memory-foam pillow (butterfly contour, 60x40x12cm)
  Green  100/100  Shenzhen Anmian Home Products Co., Ltd.
  Green   88/100  Dongguan Kangning Foam Products Co., Ltd.
  Yellow  58/100  Foshan Mengzhifang Trading Co., Ltd.
  Red     11/100  Guangzhou Kuaijie Daily Goods Co., Ltd.
Recommendation: Shenzhen Anmian Home Products Co., Ltd.
Wrote examples/verification.xlsx
Wrote examples/report.md
Wrote examples/report.html
```

## Example output

The bundled example uses **synthetic data** (fictional companies, labelled as
such in every output — not a client case study). It is designed to show the
full green → red gradient:

| Supplier | Score | Band | Quote (CNY) | vs median | MOQ | Lead | Founded | Capital (CNY) | Type |
|---|---:|---|---:|---:|---:|---:|---:|---:|---|
| Shenzhen Anmian Home Products | 100 | 🟢 Green | 34 | +17% | 200 | 18d | 2016 | 10,000,000 | factory |
| Dongguan Kangning Foam Products | 88 | 🟢 Green | 46 | +59% | 500 | 50d | 2019 | 2,000,000 | factory |
| Foshan Mengzhifang Trading | 58 | 🟡 Yellow | 24 | −17% | 100 | 10d | 2024 | 300,000 | trader |
| Guangzhou Kuaijie Daily Goods | 11 | 🔴 Red | 16 | −45% | 50 | 12d | 2026 | 80,000 | unknown |

The cheapest quote is the Red one — and the report shows exactly why:
payee name is a private individual (−25), shop ≠ licence (−10), founded this
year (−20), registered capital CNY 80k (−15), quote 45% below the median
(−14), factory/trader status unknown (−5). Full generated outputs are in
[`examples/`](examples/): `verification.xlsx`, `report.md`, `report.html`.

## What it checks

- **Three-name consistency** — business-licence name vs 1688/Alibaba shop name
  vs bank beneficiary (payee) name, with Chinese/English legal-suffix
  normalisation （有限公司 / Ltd. / Inc.). Payee mismatch is the heaviest
  single deduction: it is the classic payment-diversion pattern.
- **Entity basics** — registration status, company age, registered capital,
  whether the registered business scope （经营范围） covers your product.
- **Commercial sanity** — quote deviation from the comparison median (bait
  pricing and spec-mismatch detection), MOQ, sample price, lead-time realism.
- **Compliance & payment risk** — required certifications evidenced or not,
  personal-email-only contact, 100%-upfront or personal-account payment terms,
  claimed-factory-but-trader, platform tenure and rating.

Every rule, its points and its plain-English meaning are published in the
report itself (and in `supplier_verification/core.py: SCORING_RULES`). Bands:
**Green ≥75** proceed to samples · **Yellow 50–74** close the open questions
first · **Red <50** do not pay.

## Using your own data

Copy `examples/suppliers.synthetic.json`, replace the values with what you
collected, and re-run. CSV works too (one supplier per row):

```bash
python -m supplier_verification my-suppliers.csv --out-dir out \
    --product "Stainless steel bottle 750ml" --required-certifications "LFGB,FDA"
```

Key input ideas (full schema: [`docs/input-schema.md`](docs/input-schema.md)):

- `verified_fields` — fields you checked against a source. Only these appear
  under **Confirmed facts**; everything else is labelled supplier-claimed.
  This separation is the difference between a report and a sales brochure.
- `sources` — where each record came from, printed in the report.
- `meta.required_certifications` / `meta.product_keywords` — drive the
  certification and business-scope checks for your product.

Input errors are reported in plain language, e.g.
`error: supplier 'X': unknown field(s) licence_name -- check spelling against docs/input-schema.md`.

## Repository layout

```text
supplier_verification/
  core.py      # data model + transparent scoring rules (single source of truth)
  loaders.py   # JSON / CSV input
  report.py    # English Markdown + standalone HTML report
  excel.py     # professional Excel workbook (CSV fallback without openpyxl)
  cli.py       # command-line interface with human-readable errors
examples/      # synthetic input (JSON + CSV) and generated outputs
tests/         # 13 unit/end-to-end tests (unittest; pytest-compatible)
docs/          # input schema
```

## Tests

```bash
python -m unittest discover -s tests -v
```

Covers three-name normalisation/mismatch, scoring deductions, bait-quote
detection, band boundaries, JSON/CSV loading, validation errors, report
structure, and a full CLI run producing all three output files.

## FAQ

**Does it scrape 1688/Alibaba or query Chinese registries?**
No — deliberately. You (or your sourcing researcher) collect the data; the
tool structures, scores and reports it. That keeps it legal, offline, and
honest about provenance.

**Can a Green score be trusted for a bulk payment?**
No score replaces sighting original licence/certificate copies, confirming the
bank beneficiary, and ordering samples. Green means "worth sampling", and the
report lists the checks that remain.

**Why is a trader penalised?** It isn't. An honestly disclosed trader scores
no deduction; claiming to be a factory while evidence says trader does.

**Why median-based quote checks?** Absolute prices vary by product; deviation
from the compared set is what exposes bait pricing and spec mismatches.
Needs ≥3 quotes, otherwise the check is skipped rather than guessed.

## Keywords

supplier verification · China sourcing · supplier due diligence · 1688 ·
Alibaba · factory verification · red-flag screening · procurement ·
supplier comparison · risk scoring

## License

MIT — see [LICENSE](LICENSE). Example data is synthetic; if you publish
reports generated from real research, you are responsible for their accuracy.
