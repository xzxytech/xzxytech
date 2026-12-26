# Subtitle Post-Editing Demo — Chinese Short Drama → EN / Filipino

> Self-built demo. All dialogue lines were written for this demo;
> no client script. It shows the post-editing pass on machine-draft
> subtitles: same meaning, readable at drama speed.

## The problem

AI-translated subtitles are usually *accurate* and *unreadable*:
"Where did you hide my keys, tell me right now please?" in a 2-second
cue. Viewers read at roughly 17 characters/second; anything faster
is missed dialogue. Post-editing condenses without losing plot,
register, or the punch of the line.

## What's inside

- `samples/cues.csv` — 6 synthetic cues with timing, Chinese source,
  EN draft → final and Filipino draft → final, side by side.
- `src/check.py` — reading speed (cps), line length, cue duration,
  and overlap checks for draft vs edited text.

## Run it

```bash
python3 src/check.py            # draft vs final issue counts
python3 tests/run_tests.py      # 10 tests, zero dependencies
```

## Real demo output (synthetic cues)

```text
timing: no overlaps
en_draft: 6 cues, 10 issues
en_final: 6 cues, 0 issues
fil_draft: 6 cues, 11 issues
fil_final: 6 cues, 0 issues
```

Example edit (cue 1, 2.0s): draft "Where did you hide my keys, tell
me right now please?" (53 chars, 26.5 cps) → final "Where did you
hide my keys?" — the urgency lives in the actor's delivery, not in
extra words the viewer cannot finish reading.

## Adapting to a real project

1. Receive timed source + machine draft (SRT/ASS/CSV); timing is
   checked first, overlaps reported before editing starts.
2. Post-edit for meaning, register, and reading speed together;
   names/terms kept consistent via a series glossary.
3. Checker runs on the final file; zero mechanical issues is the
   delivery bar, then a spot watch-through for tone.
4. Deliver final file + a short note on any line that had to be
   condensed hard enough to change nuance.

## Limitations (honest)

- The checker measures readability mechanics, not translation
  accuracy or acting register — that judgment is the human pass.
- CPS/line limits here are common streaming norms; a platform's own
  style guide overrides them when provided.
- Demo cues are single-line; two-line cues and on-screen text
  (signs, chat bubbles) need the fuller workflow.

## Tests

10 tests: cps math, each flag type, overlap detection, and the
end-to-end draft-vs-final dataset for both languages.
