# Chinese QA Checker — Simplified Chinese Localization QA

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Zero dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#quick-start)
[![Tests: 42 passing](https://img.shields.io/badge/tests-42%20passing-brightgreen.svg)](#development)

**Catch the mechanical errors in English → Simplified Chinese (zh-CN)
translations before your users do** — wrong numbers, broken placeholders,
inconsistent terminology, Traditional characters leaking into Simplified
text, half-width punctuation, missing translations, and more.

Feed it a bilingual CSV/TSV/JSON file; get back a professional, severity-graded
**issue list** (styled Excel + CSV + Markdown report) that a reviewer can work
through line by line. It is an automated **pre-check** that makes human native
review faster and more reliable — it does not replace it.

```bash
git clone <this-repo> && cd chinese-qa-checker
PYTHONPATH=src python3 -m chinese_qa_checker \
    examples/sample_bilingual.csv -g examples/glossary.csv -o examples/output
# Checked 42 segments: 33 issue(s) (critical 9, major 15, minor 9); 17 clean.
#   wrote examples/output/issues.xlsx   <- Summary + colour-coded Issues sheet
#   wrote examples/output/issues.csv
#   wrote examples/output/report.md
```

No installation and no third-party packages required (Python 3.10+ standard
library only). `pip install .` also works and provides a `chinese-qa-checker`
command.

## Why this exists

General localization QA tools (Okapi CheckMate, Translate Toolkit's
`pofilter`, Xbench) are excellent but generic: they don't know that
`百分之三十` means 30%, that `請在應用程式中查看訂單狀態` is Traditional
Chinese in a Simplified deliverable, that `帐户` vs `账户` is a terminology
fight, or that a half-width comma in Chinese text looks broken. This tool is
built specifically for the EN → zh-CN pair, and for the deliverable reviewers
actually ask for: a structured issue list plus a clean file.

Typical users: localization QA reviewers, i18n engineers shipping a Chinese
UI, MTPE / AI-translation reviewers, and freelancers who want a repeatable
first pass before the human read-through.

## What it checks

| Check | Severity | Example it catches |
|---|---|---|
| `number_mismatch` | critical | Source `Save 20%` → target `立省15%`; `October 10, 2026` → `2026年10月1日`; `ten members` → `八名成员` |
| `placeholder_mismatch` | critical | `{name}` / `{count}` / `%s` dropped or renamed — the kind that crashes a UI |
| `empty_translation` | critical | Source present, target blank |
| `untranslated` | critical/major | Target identical to the English source, or no Chinese at all |
| `terminology_forbidden` / `terminology_missing` | major | Glossary says checkout = `结账`, target uses `结算台`; account = `账户`, target uses `帐户` |
| `traditional_characters` | major | `請…訂單狀態` in a Simplified file, with per-character Simplified suggestions (`請→请`) |
| `duplicate_source_inconsistent` | major | Same source `Add to cart` translated as both `加入购物车` and `添加到购物篮` |
| `currency_mismatch` | major | `$12/month` silently becoming `每月12元` |
| `url_mismatch` | major | Help URL changed or translated |
| `punctuation_*` | minor | Half-width `,` `.` in Chinese text, straight quotes, `...` instead of `……`, missing `。` |
| `length_anomaly` | minor | Target far shorter (likely omission) or far longer (likely misalignment) than expected |
| `repeated_text` | minor | Copy-paste duplication such as `已确认确认` |

Number checking understands Arabic numerals with thousands separators,
percentages (`百分之三十` = 30%), amounts, dates with English month names
(`March 3, 2027` = `2027年3月3日`), English number words (`five business
days` = `五个工作日`), and Chinese numerals (`一百二十三`, `三万五千`,
`一点五`). It deliberately ignores idiomatic uses like `等一下` / `一起` /
`一般`, and the modal verb in "you **may** cancel" is not mistaken for May.

## Example output

The bundled example ([`examples/sample_bilingual.csv`](examples/sample_bilingual.csv),
42 synthetic e-commerce/app segments with realistic planted errors, plus an
8-term [`examples/glossary.csv`](examples/glossary.csv)) produces 33 issues —
9 critical, 15 major, 9 minor — and leaves 17 clean segments unflagged.
Excerpt from the generated issue list:

| ID | Type | Severity | Source (EN) | Target (ZH) | Detail |
|---|---|---|---|---|---|
| promo-002 | `number_mismatch` | critical | Save 20% on your first order today. | 今天首单立省15%。 | source numbers not found in target: 20; target numbers not in source: 15 |
| checkout-008 | `terminology_forbidden` | major | Go to checkout to complete your purchase. | 前往结算台完成购买。 | Forbidden rendering “结算台” used for “checkout”. Use the approved term “结账”. |
| order-014 | `traditional_characters` | major | Please check your order status in the app. | 請在應用程式中查看訂單狀態。 | Traditional character(s): 單→单, 態→态, 應→应, 狀→状, 訂→订, 請→请 |
| msg-017 | `placeholder_mismatch` | critical | Hello {name}, you have {count} new messages. | 您好，您有新的消息，请及时查看。 | missing in target: {name}, {count} |
| plan-027 | `currency_mismatch` | major | The premium plan costs $12 per month. | 高级套餐每月12元。 | Source uses USD ($) but no matching currency marker in target |
| order-012 | `punctuation_halfwidth` | minor | Thank you for your order, we will ship it soon. | 感谢您的订单, 我们会尽快发货。 | Half-width punctuation in Chinese text: ,→， |

Full generated outputs are committed in
[`examples/output/`](examples/output/) — open `issues.xlsx` to see the
Summary sheet (totals, severity and issue-type breakdown) and the Issues
sheet (severity colour bands, filters, frozen header, wrapped text).

> All example segments are synthetic and written for this repository; they
> are not client data.

## Quick start

```bash
# 1. Prepare a bilingual file (CSV, TSV or JSON)
#    id,source_en,target_zh
#    ui-001,Open Settings to update your profile.,打开设置，更新您的个人资料。

# 2. (Optional) Prepare a glossary
#    source_term,approved_zh,forbidden_zh
#    checkout,结账,结算台

# 3. Run the checker
PYTHONPATH=src python3 -m chinese_qa_checker bilingual.csv -g glossary.csv -o qa-output
```

Or install it: `pip install .` then `chinese-qa-checker bilingual.csv -g glossary.csv`.

### Options

```
chinese-qa-checker INPUT [-g GLOSSARY] [-o OUT_DIR] [-f xlsx,csv,md]
                   [--min-ratio 0.18] [--max-ratio 1.40]
                   [--fail-on critical|major|minor]
```

- `-f/--formats` — which reports to write (default: all three).
- `--min-ratio/--max-ratio` — length-anomaly thresholds
  (target/source character ratio; Chinese is normally shorter than English).
- `--fail-on` — exit code 1 when an issue at that severity or higher exists,
  for CI pipelines. Bad input exits with code 2 and an actionable message.

### Input formats

- **CSV / TSV** with header `id,source_en,target_zh` (aliases such as
  `key,source,target` are accepted). UTF-8, with or without BOM — the CSV
  report is written with BOM so Excel opens Chinese correctly.
- **JSON**: a list of `{"id": ..., "source_en": ..., "target_zh": ...}`
  objects, or an object mapping id → `{source_en, target_zh}`.
- **Glossary CSV/TSV**: `source_term,approved_zh,forbidden_zh`
  (`forbidden_zh` optional, `;`-separated for several banned variants).

## How to use it in a real QA workflow

1. Export the bilingual file from your CAT tool / spreadsheet / i18n repo.
2. Run the checker with the project glossary.
3. Fix confirmed **critical** issues first (data and placeholders), then
   **major** (terminology, script, consistency), then **minor** polish.
4. Re-run until the automated list is clean, then do the human native
   read-through for meaning, tone and fluency — the part no rule-based
   tool can judge.
5. Deliver the issue list + the corrected clean file; the Summary sheet
   doubles as the QA sign-off snapshot.

## Limitations (read this before trusting it)

- **Pre-check, not proofreading.** It cannot judge mistranslation, tone,
  register, or unnatural phrasing. A clean report means "no mechanical
  issues found", not "translation approved". Human native review is still
  required.
- Traditional-character detection uses a curated table of ~250 common
  unambiguous Traditional forms. Rare characters and Taiwan/Hong Kong word
  choices written in Simplified characters (e.g. `程式` for "program") need
  human eyes.
- Number comparison is value-based: `1,250` vs `1250` passes, and a number
  that legitimately changes format (e.g. spelled-out dates) can still flag
  for human confirmation. Flags are candidates, not verdicts.
- Length ratios are heuristics tuned for UI/marketing strings; very short
  labels are exempt. Tune `--min-ratio/--max-ratio` for legal or literary text.
- English number words cover common cases (`twenty`, `one hundred`,
  `three thousand`); ordinals (`first`, `2nd`) are not compared.

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v   # 42 tests
```

Every check type has at least one positive and, where false alarms are a
risk, one negative test (idiomatic `一下`, decimal points, brand names,
modal "may", clean Simplified text). The example statistics are pinned by a
test, so the README numbers cannot silently drift from reality.

```
chinese-qa-checker/
├── src/chinese_qa_checker/
│   ├── checker.py    # loaders + all checks (numbers, glossary, script, …)
│   ├── report.py     # CSV / Markdown / styled-Excel writers (stdlib only)
│   └── cli.py        # command line, friendly errors, CI exit codes
├── examples/         # synthetic sample + glossary + generated issue list
└── tests/            # unittest suite, one class per check family
```

## Roadmap

- XLIFF / PO input (the formats CAT tools export natively)
- Do-not-translate list and brand-term protection
- Configurable severity per check; suppression list for accepted flags
- Optional `openpyxl` styling extras (the current writer is dependency-free)

Issues and pull requests welcome — especially real-world false positives,
with the segment pair that triggered them.

## License

[MIT](LICENSE). Built as an original tool; check categories were informed by
the public documentation of open-source localization QA tools such as Okapi
CheckMate and Translate Toolkit's `pofilter`, but no code was copied.

---

*Keywords: chinese localization QA · translation QA · i18n checker ·
Simplified Chinese · zh-CN · EN to Chinese · terminology consistency ·
glossary check · placeholder check · MTPE · LQA issue list*
