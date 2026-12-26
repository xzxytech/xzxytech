# Chinese Localization QA Demo — English → Simplified Chinese

> Self-built demo with synthetic UI strings. Not client work. It shows
> the mechanical QA pass I run before a human native-speaker review:
> the checks that catch broken placeholders, changed numbers, missing
> strings, and glossary drift before they ship.

## The problem

Machine- or vendor-translated Chinese UI copy fails in predictable,
expensive ways: a `{count}` placeholder disappears and the app crashes
or shows a blank, "$50" becomes "$60", a key is never translated, the
same term is translated three ways, half-width punctuation leaks into
Chinese text. A human reviewer reading 2,000 strings will miss these;
a mechanical pass will not.

## How it works

```mermaid
flowchart LR
    A[en.json source] --> D{Per-key checks}
    B[zh.json target] --> D
    C[glossary.json<br/>approved + forbidden terms] --> D
    D --> E[missing / empty / untranslated]
    D --> F[placeholder + number mismatch]
    D --> G[glossary violations]
    D --> H[punctuation / leftover English / length]
    E --> I[Issue list: error vs warning]
    F --> I
    G --> I
    H --> I
    I --> J[Human reviewer fixes<br/>only flagged keys]
```

Checks (errors block release, warnings need a human glance):

- **Missing key / empty / identical to source** — untranslated strings.
- **Placeholder mismatch** — `{name}`, `%s`, `%1$s` must survive exactly.
- **Number mismatch** — prices, days, percentages must not change.
- **Glossary** — approved term required, forbidden variants flagged
  (e.g. refund = 退款， never 退钱）.
- **Half-width punctuation** in Chinese copy （？！，。；：).
- **Leftover English** words hiding inside Chinese sentences.
- **Length expansion** — target far longer than source risks UI overflow.
- **Extra keys** in the target that no longer exist in the source.

## Run it

```bash
python3 src/qa.py               # demo on synthetic strings in data/
python3 tests/run_tests.py      # 11 tests, zero dependencies
```

## Real demo output (synthetic data, 12 keys)

```text
keys_checked: 12   issues: 8   errors: 5   warnings: 3   clean_keys: 5

- cart_items     placeholder_mismatch  {count} lost in translation
- free_shipping  number_mismatch       $50 became $60
- discount       untranslated          identical to English source
- support_hours  empty                 translation is blank
- track_order    missing_key           key absent in zh file
- delete_confirm halfwidth_punctuation use ？ instead of ?
- size_guide     leftover_english      "size guide" left untranslated
- promo_banner   extra_key             not in source file
```

## Adapting to a real project

1. Point it at the client's locale files (JSON here; CSV/PO/XLSX are
   format adapters around the same checks).
2. Build the glossary with the client: product terms, brand names that
   must stay English, forbidden variants from past mistakes.
3. Run on every delivery; translator fixes flagged keys only.
4. Human native review then focuses on tone and accuracy, not hunting
   broken placeholders.

## Limitations (honest)

- Mechanical checks only — it cannot judge whether a translation reads
  naturally or matches brand tone. That is the human review step.
- Glossary matching is substring-based; context-dependent terms need
  reviewer judgment.
- Demo covers Simplified Chinese punctuation/terms; Traditional Chinese
  needs its own glossary and variant checks.

## Tests

11 tests cover clean pairs, missing/empty/untranslated, placeholder
formats, number changes, glossary rules, punctuation, leftover English,
extra keys, and the end-to-end synthetic dataset. All passing.
