# B2B Lead List Builder & Validator

**Turn a messy company CSV into a deduplicated, graded, source-linked Excel lead list — public company-level data only, no scraping, no personal emails.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#quick-start)
[![Tests: 22 passing](https://img.shields.io/badge/tests-22%20passing-brightgreen.svg)](#tests)

*Keywords: b2b lead list builder · b2b data cleaning · company deduplication · lead list validation · CRM data quality · prospect list cleanup*


Built for the list-cleanup work sales teams, agencies and freelancers actually get handed: the same company three times under three name spellings, websites pasted five different ways, half the rows missing a source, and no way to tell which rows are safe to use. This tool cleans, deduplicates and grades that list — and shows its reasoning on every row.

## Quick start

No installation, no dependencies — Python 3.10+ standard library only.

```bash
git clone <this-repo> && cd b2b-lead-list-tool

# Try it on the bundled synthetic example (28 messy rows):
python3 leadlist.py examples/synthetic_companies_raw.csv \
  -o examples/synthetic_companies_cleaned.csv \
  --xlsx examples/synthetic_companies_cleaned.xlsx \
  --report examples/run_report.json

# Your own list:
python3 leadlist.py raw_companies.csv -o cleaned_leads.csv --xlsx cleaned_leads.xlsx
```

Console output for the example:

```text
wrote 23 cleaned rows -> examples/synthetic_companies_cleaned.csv
wrote Excel workbook -> examples/synthetic_companies_cleaned.xlsx
wrote run report -> examples/run_report.json
input 28 rows -> 23 companies (4 duplicates merged, 1 blank skipped) | grades A=16 B=4 C=3 | avg completeness 88.6/100
dropped personal-data columns (compliance): Contact Email
```

## Example output

Excerpt from `examples/synthetic_companies_cleaned.csv` (all example companies are **synthetic**, on reserved `.example` domains):

| Company | Domain | Score | Grade | Grade reasons (abridged) | Missing |
|---|---|---:|---|---|---|
| Northwind Logistics Inc. | northwindlogistics.example | 100 | **A** | valid company domain; source link present; contact page on company domain; merged rows 1, 2 | — |
| Cedar & Stone Construction LLC | cedarstone.example | 100 | **A** | valid company domain; source link present; merged rows 5, 6 | — |
| Pinnacle Legal Partners | pinnaclelegal.example | 90 | **B** | valid company domain; **no source link** | source_url |
| LinkedIn Only Consulting | linkedin.com | 88 | **B** | **platform/directory domain, not company website**; source link present | contact_page |
| Broken Domain Traders | broken_domain | 58 | **C** | underscore in domain; no TLD; no source link | website, contact_page, source_url |
| Mystery Ventures | — | 20 | **C** | no website/domain; no source link | industry, country, city, company_size, contact_page, source_url |

The Excel workbook has three sheets:

- **Leads** — the cleaned list: navy header, banded rows, color-coded grades (A green / B amber / C red), frozen header, auto-filter, print-ready landscape.
- **Summary** — data-quality report: input/output counts, duplicates merged, grade distribution, average completeness, dropped personal-data columns.
- **Merged duplicates** — audit trail of every merge: which rows combined, which row was kept, and any conflicting values that were flagged instead of overwritten.

Every row also carries `source_url`, `verification_date`, `verification_method`, `missing_fields` and `issues`, so a client can audit any record back to where it came from.

## What it does

- **Deduplication** — merges rows by canonical company domain (`www.acme.com/about` = `acme.com`), then by normalized name + country with legal-suffix stripping (`Acme Widgets, Inc.` = `ACME WIDGETS`; `Cedar & Stone LLC` = `Cedar and Stone`). Same name in different countries, or with conflicting own-domains, is *not* merged. Platform domains (LinkedIn, Facebook, directories…) never act as a merge key.
- **Survivorship merge** — the most complete row wins, gaps are filled from duplicates, all source links are preserved, and conflicting values are logged in `issues` rather than silently overwritten.
- **Normalization** — websites to `https://domain`, countries to `United States (US)` style, headcounts to standard buckets (`120` → `51-200`), placeholder junk (`N/A`, `unknown`, `-`) to empty.
- **Validation** — domain format checks (underscores, IPs, missing TLD, platform domains), unparseable URLs dropped with a recorded reason. Dirty rows never crash the run; bad input files get plain-language errors.
- **Completeness score (0–100)** — weighted field coverage: name 20, website 20, industry 12, contact page 12, country 10, company size 10, source 10, city 6.
- **Confidence grade A / B / C** — A: score ≥ 80, valid own domain, source link present. B: usable (≥ 55) with flagged gaps. C: needs manual research before outreach. Every grade ships with human-readable reasons.
- **Flexible input** — common header aliases (`Company`, `Domain`, `Sector`, `Employees`, `Headcount`…), comma/semicolon/tab delimiters, UTF-8 BOM, blank rows skipped.
- **Optional live check** — `--check-live` sends exactly one HTTP status request to each client-supplied homepage (HEAD, GET fallback, ~2 req/s, identifiable user agent). Off by default; an unreachable homepage caps the grade at B.

## Input format

Any CSV with a header row. Recognized columns (aliases in parentheses):

```csv
Company Name,Website,Industry,Country,City,Employees,Contact Page,Source URL,Notes
Acme Widgets Inc.,acme-widgets.example,Manufacturing,USA,Chicago,120,acme-widgets.example/contact,https://directory.example/acme,
```

Only `Company Name` is effectively required — everything else is scored and flagged when missing. Messy values are expected and handled.

## Compliance boundary

This is a **list organization and validation** tool, by design:

- ✅ Public, company-level information only: company name, website, industry, country/city, size band, public contact page, source link.
- ✅ Personal-data columns found in the input (person names, emails, direct phones, personal profile URLs) are **dropped automatically** and reported — they never reach the output.
- ❌ No scraping or crawling. The only optional network activity is one status check of a homepage *you* supplied (`--check-live`, off by default).
- ❌ No personal email collection, no email-pattern guessing, no enrichment APIs, no login-walled or paywalled sources.

You are responsible for having a lawful basis to hold and use the lists you process, and for respecting applicable privacy law (e.g. GDPR/PECR, CAN-SPAM) and platform terms in your outreach.

## CLI reference

```text
usage: leadlist.py [-h] [-o OUTPUT] [--xlsx PATH] [--report PATH]
                   [--check-live] [--verified-date YYYY-MM-DD] input

  input                    raw company list CSV (messy is fine)
  -o, --output             cleaned CSV path (default: cleaned_leads.csv)
  --xlsx PATH              also write the 3-sheet Excel workbook
  --report PATH            also write a JSON run report
  --check-live             opt-in homepage HTTP status check (default: off)
  --verified-date DATE     verification date stamped on rows (default: today)
```

## Use as a library

```python
from b2b_lead_list import run_pipeline, write_csv

result = run_pipeline("raw_companies.csv")          # or an open text stream
print(result.summary)                               # counts, grades, drops
write_csv(result.rows, "cleaned_leads.csv")
```

## Tests

22 unit tests covering name/domain normalization, deduplication rules (including the do-not-merge cases), scoring, grading, personal-column dropping, dirty-data robustness, friendly errors, and CSV/XLSX output validity:

```bash
python3 -m unittest discover -s tests -v
```

## Project structure

```text
b2b-lead-list-tool/
├── leadlist.py                  # run without installing
├── b2b_lead_list/
│   ├── core.py                  # normalization, dedupe, scoring, grading
│   ├── cli.py                   # command-line interface
│   └── xlsx_writer.py           # styled Excel writer (stdlib only)
├── examples/
│   ├── synthetic_companies_raw.csv       # 28 messy synthetic rows
│   ├── synthetic_companies_cleaned.csv   # generated output
│   ├── synthetic_companies_cleaned.xlsx  # generated workbook (3 sheets)
│   └── run_report.json                   # generated run report
└── tests/test_core.py
```

## Roadmap

- Fuzzy near-duplicate *review queue* (flag likely matches for a human instead of auto-merging)
- Exclusion-list / suppression-file cross-check
- Configurable scoring weights via JSON

Issues and pull requests welcome — especially real-world messy-header examples (company-level data only, please).

## License

[MIT](LICENSE)
