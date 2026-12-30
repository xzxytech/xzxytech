# AI Content Fact-Check Workbook

**Turn an AI-generated (or human) draft into a structured fact-checking
workbook: every checkable claim extracted, risk-graded with transparent
rules, matched to the kind of primary source that can settle it, and
laid out with status / verdict / evidence columns for a human reviewer.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#quick-start)
[![Tests: 33 passing](https://img.shields.io/badge/tests-33%20passing-brightgreen.svg)](#tests)

*Keywords: AI content fact checking · claim extraction · editorial QA ·
fact-check workbook · Excel review checklist · content verification workflow*

> **Honest boundary, up front:** this tool **does not verify truth
> automatically**. It does not browse, does not call an AI model, and
> never labels a claim true or false. It structures the human
> verification workflow — find the claims, prioritise the dangerous
> ones, say what kind of source would settle each, and leave an audit
> trail (verdict + evidence link + date + reviewer) when a person has
> actually checked. A risk grade means "dangerous to publish
> unchecked", not "wrong".

## Why this exists

AI drafts fail in predictable places: invented percentages, stale
prices, dates that are off by a year, "studies show" with no study,
superlatives nobody can prove, and medical / financial / legal wording
that carries real liability. Reviewers reading top-to-bottom miss them
because the risky sentences look exactly like the safe ones. This tool
pulls those sentences into a checklist, grades them, and makes
"checked" mean something auditable: a verdict, a primary-source link,
and a date.

## Quick start

No installation, no dependencies — Python 3.10+ standard library only.

```bash
git clone <this-repo> && cd fact-check-workbook

# Try it on the bundled synthetic example (invented company and figures):
python3 factcheck.py examples/synthetic_ai_draft.md \
  --xlsx examples/synthetic_ai_draft_fact_check.xlsx \
  --md   examples/synthetic_ai_draft_fact_check.md \
  --csv  examples/synthetic_ai_draft_claims.csv

# Your own draft (Markdown or plain text):
python3 factcheck.py draft.md

# Or a CSV of claims you already listed:
python3 factcheck.py claims.csv
```

Console output for the example:

```text
wrote Excel workbook -> examples/synthetic_ai_draft_fact_check.xlsx
wrote Markdown report -> examples/synthetic_ai_draft_fact_check.md
wrote claims CSV -> examples/synthetic_ai_draft_claims.csv
claims 14 (High 11 / Medium 3 / Low 0; 1 duplicate(s) removed) — risk grades prioritise human checking; they are not verdicts.
```

The synthetic draft is a product article for an invented pillow
company. Opinion lines ("feels wonderful, you will love it"),
instructions ("click the button"), headings and code blocks are
skipped; 15 checkable sentences are extracted, one exact duplicate is
merged (with a note), leaving **14 claims: 11 High risk, 3 Medium**.
Highest-scoring claims from the real generated report:

| ID | Risk | Score | Claim (synthetic) | Why it is flagged |
|---|---|---:|---|---|
| C006 | High | 100 | Revenue grew to $4.2 million in 2024, according to the company. | money + date + financial + attribution |
| C001 | High | 95 | …cut snoring by 62% in a 2025 trial of 1,240 adults. | percentage + quantity + date + named entity |
| C014 | High | 85 | 这款枕头在2025年卖出了50万只，用户满意度达到98%。 | percentage + quantity + date (Chinese supported) |
| C009 | High | 65 | The Aurora Pillow was ranked #1 in a roundup of sleep products. | absolute + ranking |
| C011 | Medium | 10 | Most customers say their mornings feel significantly better. | vague quantity only |

## What you get

**Excel workbook** (`.xlsx`, written with the standard library only —
no openpyxl needed):

- **Claims** — one row per claim in document order: original wording,
  type, colour-coded risk (High red / Medium amber / Low green), risk
  score, why it was flagged, suggested source to check, then the
  reviewer's columns — **Status** and **Verdict** as real Excel
  dropdowns, Evidence URL, Evidence date, Reviewer, Notes, and the
  source location in the draft. Frozen header, auto-filter,
  print-ready landscape.
- **Summary** — counts by risk and type, duplicates removed, how many
  claims still lack a verdict, and the honest-boundary note.
- **Rules** — the full scoring table below, inside the workbook, so a
  reviewer never has to trust a black box.

**Markdown report** — the same claims as a review queue (highest risk
first), a claim-by-claim worksheet with fill-in verdict/evidence
lines, and a sign-off checklist. Good for pasting into a doc, issue or
pull request.

**Optional claims CSV** (`--csv`) — the Claims sheet as CSV for other
tooling.

## How claims are graded (transparent rules)

Extraction is rule-based and readable in
[`fact_check_workbook/core.py`](fact_check_workbook/core.py). A
sentence becomes a claim when it carries at least one checkable
signal; points add up (cap 100), **High ≥ 25, Medium ≥ 10, Low < 10**.
Any specific number, date, regulated-domain term or absolute wording
is therefore High on its own — those are the claims that embarrass or
endanger a publisher when wrong.

| Signal | Points | Risk alone | Suggested source to check |
|---|---:|---|---|
| Specific percentage (37%) | 35 | High | official statistics / original dataset + methodology |
| Specific money amount / price | 35 | High | official pricing page (dated) or company filing |
| Medical / health wording | 35 | High | peer-reviewed paper / systematic review; regulator or guideline |
| Financial wording | 35 | High | company filing / annual report; regulator or exchange data |
| Legal / regulatory wording | 35 | High | statute, regulation or regulator guidance (primary text) |
| Absolute / superlative (always, never, best, #1, guaranteed) | 35 | High | primary evidence + deliberate counterexample search |
| Ranking (top 10, ranked #3) | 30 | High | the ranking itself: publisher, methodology, date |
| Specific number / quantity | 25 | High | original dataset or official statistics release |
| Specific date or year | 25 | High | primary announcement, filing or archive record |
| Attributed claim (studies show, according to…) | 20 | Medium* | the cited study/report itself, not coverage of it |
| Comparison (faster than, cheaper than) | 15 | Medium* | both sides, same basis and date |
| Prediction / forecast | 15 | Medium* | forecaster's report: assumptions, horizon, date |
| Vague quantity (most, significantly) | 10 | Medium | a source with the actual count and denominator |
| Vague date (last year, recently) | 10 | Medium | a dated primary record |
| Named entity (person, company, product, place) | 10 | Medium | official company / organisation page or filing |
| No signal (hand-listed general assertion) | 0 | Low | the primary source closest to the claim |

\* Medium signals become High when combined with any other signal —
"studies show" plus a percentage is exactly the pattern that needs a
source opened, not skimmed.

Details worth knowing:

- Wrapped paragraph lines are joined before sentence splitting, and
  decimals/abbreviations (`2.5 times`, `Co.`, `U.S.`) don't break
  sentences. Headings, code fences and HTML comments are ignored;
  bullets and table rows are checked as claims.
- Spelled-out quantities count when they quantify something
  ("three colours"), not as pronouns ("one of the colours").
- Basic Chinese signals are supported （百分比/金额/日期/医疗·金融·法律
  词/绝对化表述）, e.g. `满意度达到98%`, `2025年卖出了50万只`.
- Exact duplicates (case/punctuation-insensitive) are merged into one
  row, with the other locations noted — a claim repeated three times
  is checked once, and the audit trail shows it appeared three times.
- Status options: `Not checked / In progress / Checked /
  Needs follow-up / Cannot verify`. Verdict options: `Supported /
  Partly supported / Unsupported / Contradicted / Outdated /
  Opinion / not checkable`.

## Input formats

```bash
python3 factcheck.py draft.md            # extract claims from prose (auto)
python3 factcheck.py article.txt         # same, plain text
python3 factcheck.py claims.csv          # CSV list of claims (auto)
python3 factcheck.py notes.txt --mode claims   # one claim per line
python3 factcheck.py draft.md --title "Q3 landing page" --csv claims.csv
```

CSV input recognises a `claim` column (aliases: `text`, `statement`,
`assertion`, `sentence`, `断言`) and preserves review fields you
already filled (`status`, `verdict`, `evidence_url`, `evidence_date`,
`reviewer`, `notes`) — so a half-reviewed list can be re-graded
without losing work. See
[`examples/synthetic_claims.csv`](examples/synthetic_claims.csv)
(4 synthetic claims → 3 High / 1 Low, one verdict pre-filled to show
the shape). An empty or claim-free input still produces the workbook
and report as an empty template, with a warning — never a crash.

## Using it as a review service workflow

1. **Extract** — run the tool on the draft; send the workbook, not a
   vague "looks fine".
2. **Triage** — filter Risk = High; those get checked first or cut.
3. **Verify** — for each claim, open the suggested kind of primary
   source (not another summary, not the AI's own citation). Record
   verdict, evidence URL and the source's date.
4. **Fix or soften** — unsupported absolutes get rewritten, percentages
   regain their denominator and date, stale prices get re-dated.
5. **Sign off** — the Markdown checklist: every High claim has a
   verdict + evidence or was removed; reviewer and date recorded.

## Limitations (honest)

- **It does not verify truth automatically.** No browsing, no model
  calls, no true/false labels. Human verification against primary
  sources is the product; this is the checklist that makes it
  systematic.
- **Extraction is heuristic.** Rule-based signals will miss implicit
  claims ("our award-winning team" with no name or date) and will
  occasionally flag harmless sentences. Treat the list as a floor, not
  a ceiling: add missed claims by hand (dropdowns extend 20 rows past
  the last claim) or via `--mode claims`.
- **Risk ≠ wrongness.** A correct, well-sourced 62% still grades High,
  because publishing it unchecked would be reckless. Conversely a Low
  claim can still be false.
- **Source suggestions are categories, not links.** "Company filing"
  tells the reviewer where to look; finding and reading the actual
  filing is the human step this tool refuses to fake.
- English-first, with basic Chinese signal support; other languages
  will mostly surface numbers, dates and absolutes only.
- One sentence = one claim. A sentence packing three figures is one
  row; split it in the draft or in the CSV if each figure needs its
  own verdict.

## Project layout

```text
factcheck.py                     # zero-install entry point
fact_check_workbook/
  core.py                        # extraction, signals, risk grading, dedupe
  report.py                      # workbook sheets + Markdown report
  xlsx_writer.py                 # styled .xlsx writer (stdlib only, dropdowns)
  cli.py                         # command-line interface
examples/
  synthetic_ai_draft.md          # invented draft (labelled synthetic)
  synthetic_ai_draft_fact_check.xlsx / .md / _claims.csv   # generated outputs
  synthetic_claims.csv           # CSV-input example
tests/test_core.py               # 33 tests
```

## Tests

```bash
python3 -m unittest discover -s tests -v   # 33 tests, zero dependencies
```

Coverage: extraction (percentage/money/date/absolute/medical/financial/
legal/named-entity/vague/Chinese), opinion & instruction skipping,
heading/code-fence exclusion, wrapped paragraphs, decimal/abbreviation
sentence splitting, spelled-out numbers, grading thresholds, source
suggestions, deduplication, summary counts, prioritisation, CSV
aliases and preserved review fields, empty inputs, xlsx validity
(sheets, dropdowns, well-formed XML), Markdown report shape and
escaping, and CLI end-to-end including the synthetic example's exact
counts (14 claims, 11 High / 3 Medium, 1 duplicate removed).

## About this project

Self-built portfolio tool. All example companies, products and figures
are **synthetic** and labelled as such; this is **not a client case
study** and no real draft was fact-checked to produce it. It grew out
of a market-research demo (competitor snapshot tables) into a
product-grade editorial-QA workflow: same discipline — structured
tables, transparent rules, honest limits — applied to the claims
inside AI-generated content.

## License

MIT — see [LICENSE](LICENSE).
