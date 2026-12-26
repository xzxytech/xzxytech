# Content Marketing Automation — Review-First Repurposing Demo

> **Honest label:** self-built demo with synthetic data. No client work, no
> real accounts, no invented results. Nothing in this repo posts anything.

## The problem

One good article should become a LinkedIn post, an X thread, and a
newsletter section — but copy-pasting the same paragraph everywhere reads
like a robot, and fully automatic posting is how brands publish mistakes.
The bottleneck is not generation; it is **reviewed, platform-shaped
drafts** a human can approve in minutes.

## What this demo does

1. **Source** — synthetic articles/notes (`data/source_articles.json`:
   title, body, audience, tone, tags).
2. **Atomize + rewrite** — extracts the most reusable sentences (prefers
   ones with numbers/concrete verbs, never invents facts) and rewrites
   them with deterministic per-platform templates: LinkedIn post,
   numbered X thread (each post ≤ 280 chars), newsletter (subject
   < 50 chars). Zero paid dependencies; an optional LLM slot exists in
   code but is a **disabled mock** — no API key, no network.
3. **Quality gate** — flags clichés, over-length X posts, and long
   subject lines with coded notes; too-short sources are rejected with
   `[ERROR_TOO_SHORT]` instead of producing weak drafts.
4. **Human review queue** — drafts land in `output/review_queue.csv`,
   shaped like a Google Sheet (`draft_id, platform, draft_text, status,
   quality_notes, reviewer_note, scheduled_for`). Status starts
   `pending`; a human sets `approved` / `rejected`. Re-running
   generation never duplicates rows or overwrites a human decision.
5. **Mock scheduling** — only `approved` drafts get a staggered schedule
   record (`output/schedule_mock.json`, `publish_mode: mock_disabled`,
   `published: false`). **Nothing is auto-published.**

```mermaid
flowchart LR
    A[Source article / notes] --> B[Atomize: key sentences]
    B --> C[Template rewrite<br/>LinkedIn · X thread · Newsletter]
    C --> D[Quality gate<br/>clichés · length · duplicates]
    D --> E[(Review queue CSV<br/>status: pending)]
    E -->|human approves| F[Mock schedule record]
    E -->|human rejects / pending| G[Excluded, kept for audit]
    F -.->|disabled by design| H[Platform posting]
```

## Run it

Requires Python 3.10+ (standard library only).

```bash
python3 src/content_pipeline.py demo       # end-to-end, synthetic review
python3 src/content_pipeline.py generate   # drafts -> output/review_queue.csv
# ...a human edits status to approved/rejected in the CSV...
python3 src/content_pipeline.py schedule   # approved only -> schedule_mock.json
python3 -m unittest discover -s tests -v   # 15 tests
```

### Real demo output (actual run, fixed demo dates for reproducibility)

```text
Content marketing automation — demo run (synthetic data)
sources=3 drafts=9 errors=0
review queue: pending=3 approved=5 rejected=1
mock schedule records=5 published=0 (publishing is disabled by design)
  2027-01-05 09:00  linkedin   src-001-linkedin
  2027-01-05 12:30  x_thread   src-001-x_thread
  2027-01-06 09:00  linkedin   src-002-linkedin
  2027-01-05 08:00  newsletter src-002-newsletter
  2027-01-06 12:30  x_thread   src-003-x_thread
wrote .../output/review_queue.csv
wrote .../output/schedule_mock.json
```

The demo simulates a human review (approve 5, reject 1, leave 3 pending
on purpose) so you can see that pending/rejected drafts never reach the
schedule. One generated LinkedIn draft, verbatim from the queue:

```text
Why your onboarding email gets ignored

For solo SaaS founders, the short version:
- Most onboarding emails fail in the first 10 seconds because they describe the product instead of the next action.
- In our synthetic sample, 7 of 10 welcome emails opened with a company history paragraph.
- A better first email asks for one small action and explains what happens after it.

Which of these would you test first?
```

## Tests

15 unit tests, all passing (`python3 -m unittest discover -s tests`):
atom extraction, too-short rejection, 3 platform drafts per source,
non-identical platform text, X ≤ 280 chars, subject < 50 chars, cliché
gate, CSV round-trip, review transitions + no silent overwrite,
re-run merge keeping human decisions, approved-only scheduling,
same-platform day staggering, disabled LLM slot, end-to-end demo counts
(3 sources → 9 drafts → 5 approved → 5 mock records → 0 published).

## Limits — read before promising a client anything

- **No auto-publishing.** Platform APIs gate it: X posting generally
  needs a paid developer tier, LinkedIn needs an approved app with the
  right permissions, and Substack has no official public posting API
  (drafts are normally created manually). A client build checks the
  client's actual API access first, then scopes posting — or keeps the
  human-posts step, which many small teams prefer.
- **Template rewriting is not copywriting.** Drafts reuse the source's
  own sentences; expect a light human edit. The optional LLM slot can
  improve fluency in a client build (client's own API key), with the
  same review gate.
- **CSV simulates Google Sheets.** Same columns/status flow; wiring a
  real Sheet (or Notion) is a small, well-understood step in a client
  build, not done here.
- **No analytics.** No engagement data is collected or claimed.

## Optional n8n skeleton

`n8n/content-marketing-workflow.json` mirrors the same flow for n8n
(manual trigger → read queue → only-approved filter → mock schedule
record). The publish HTTP node is **disabled** and points at
`example.invalid`. Import it to see the shape; configure your own Sheet
and credentials before any real use.

## Docs

- `docs/learning-notes.md` — public projects studied for structure
  (nothing copied) and what was deliberately changed.
- `docs/client-qa.md` — five common client questions, honest answers.
