# Translation & Proofreading Demo — EN→ZH / EN→ES / EN→PT

> Self-built demo. All source texts were written for this demo; no
> client material. It shows the two-pass workflow I use: a mechanical
> consistency check first, then a human proofread for naturalness.

## The problem

Proofreading fails mechanically before it fails linguistically: a
"20%" becomes "25%", a `{order_id}` placeholder disappears, the same
term is translated two ways. Across hundreds of segments a human
reader misses these; a script does not. The script clears the
mechanical layer so the human pass can focus on tone and accuracy.

## What's inside

- `samples/pairs.json` — 6 segments (EN→ZH, EN→ES, EN→PT), each with
  source / draft / proofread text and a note on what was fixed and why.
- `samples/glossary.json` — approved terms per language pair.
- `samples/checklist.md` — the 8-point proofreading checklist.
- `src/check.py` — number, placeholder, and glossary consistency checks.

## Run it

```bash
python3 src/check.py            # checks draft vs proofread on the samples
python3 tests/run_tests.py      # 10 tests, zero dependencies
```

## Real demo output (synthetic samples, 6 segments)

```text
--- draft ---
- zh-1 (en-zh)  number_mismatch ['3', '30'] -> ['30', '5']
- zh-1 (en-zh)  placeholder_mismatch ['{order_id}'] -> []
- zh-2 (en-zh)  glossary 'bottle' should be '保温杯'
- es-1 (en-es)  number_mismatch ['20', '20', '50'] -> ['20', '25', '50']
- es-2 (en-es)  placeholder_mismatch ['{name}'] -> []
- pt-2 (en-pt)  number_mismatch ['2'] -> ['3']
segments: 6   issues: 6
--- proofread ---
segments: 6   issues: 0
```

## Adapting to a real project

1. Agree the glossary and register (formal/informal) before starting.
2. Translate/proofread in segments; run the checker on every delivery.
3. Fix flagged segments, then a final read-aloud pass for naturalness.
4. Deliver with a short change log for anything non-obvious.

## Limitations (honest)

- The script checks consistency, not correctness or style. A fluent
  but wrong translation passes it; the human pass is the quality gate.
- Glossary matching is substring-based; context-dependent terms need
  reviewer judgment.
- Samples are short marketing/UI-style texts. Legal, medical, or
  literary work needs subject-matter review beyond this workflow.

## Tests

10 tests: extraction, clean segment, number/placeholder/glossary
flags, empty target, and the end-to-end draft-vs-proofread dataset.
