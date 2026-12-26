# API / Webhook Automation — Reliable Event Intake (Demo)

> **Honest label:** This is a **self-built demo** with **synthetic data only**.
> It has not been connected to any real client system, carries no client
> metrics, and sends nothing anywhere: the downstream and alert nodes are
> disabled placeholders (`example.invalid`).

## The problem

Webhook senders deliver **at least once**: they retry on timeouts and 5xx,
so the same event arrives twice; downstream APIs fail transiently; and a
payload that fails silently becomes a missing order or duplicate email days
later. A naive "webhook → do the thing" workflow has no defence against any
of that.

This demo shows the standard reliability pipeline, implemented twice with
identical policy constants: a zero-dependency Python reference and an
importable n8n workflow.

```mermaid
flowchart LR
    A[Webhook POST] --> B{Verify HMAC<br/>+ timestamp window}
    B -- invalid/stale --> R[Reject + audit]
    B -- ok --> C{Validate schema}
    C -- invalid --> R
    C -- ok --> D{Idempotency claim<br/>event_id + payload hash}
    D -- duplicate --> S[200 duplicate_ignored<br/>no side effect]
    D -- same id, new payload --> X[Conflict + audit]
    D -- new --> E[Deliver to downstream]
    E -- 2xx --> F[Delivered + audit]
    E -- 408/425/429/5xx --> G{Attempts left?<br/>max 4, backoff 1s→30s cap, full jitter}
    G -- yes --> E
    G -- no --> H[Dead letter + alert placeholder DISABLED]
    E -- other 4xx --> H
```

Key decisions:

- **Verify before parsing trust**: HMAC-SHA256 over `timestamp + "." + raw_body`,
  constant-time compare, 300s replay window.
- **Claim the idempotency key before the side effect**, so a retry can never
  re-run the downstream call. Same id + same payload = duplicate (safe 200);
  same id + different payload = conflict, surfaced instead of silently merged.
- **Retry only what can succeed**: 408/425/429/5xx retry with capped
  full-jitter exponential backoff (max 4 attempts); other 4xx go straight to
  the dead-letter list.
- **Everything is audited**: accepted, each attempt, delivered, duplicate,
  conflict, rejection, dead letter, and the (disabled) alert placeholder.
- **Sending is off by default**: `ALERT_ENABLED = False` in Python; both HTTP
  nodes in n8n are `disabled` with placeholder URLs.

## Run it (Python 3.10+, standard library only, no network)

```bash
python3 demo.py
python3 -m unittest discover -s tests -v
```

Real output from `python3 demo.py` (synthetic events in
`examples/synthetic_events.json`; downstream is a scripted stub:
event 002 fails 503 twice then succeeds, event 003 always 503):

```text
evt_demo_001: delivered attempts=1 delays=[]
evt_demo_002: delivered attempts=3 delays=[0.639, 0.05]
evt_demo_003: dead_letter attempts=4 delays=[0.275, 0.446, 2.946] last downstream status 503
duplicate resend of evt_demo_001 -> duplicate
same id, changed payload      -> conflict
wrong signature               -> rejected
audit entries: 18 | dead_letters: 1 | alerts actually sent: 0 (placeholder, enabled=False, would-send records: 1)
```

Tests: **15 passed** (`unittest`), including parity tests that parse the n8n
workflow JSON and assert its policy constants, webhook path, required fields,
and disabled/placeholder sending nodes match the Python implementation.

## n8n workflow

Import `workflows/n8n-webhook-automation.json` (inactive on import):
Webhook Trigger → Validate Event → Idempotency Claim → Is New Event? →
Downstream API (**disabled placeholder**) → Retry Policy → Audit Log →
Respond, with an Alert node (**disabled placeholder**) on the failure path.
Policy constants live in the Validate node and are parity-tested against
Python. Before any real use: add header-auth/HMAC verification over the raw
body with a credential-stored secret, replace static-data dedup with a
database unique constraint, and point the placeholders at real endpoints.

## Limits (what production would still need)

- In-memory dedup/audit/dead-letter stores — swap for a DB unique constraint
  + durable queue so restarts and multiple instances stay safe.
- No HTTP server included; `WebhookProcessor.process()` is the unit a
  framework route (or the n8n trigger) would call.
- No secret rotation, per-source keys, rate limiting, payload-size cap,
  ordering guarantees, or replay UI — all noted as hardening steps, none
  faked here.
- The demo secret in code is a labelled synthetic placeholder, not a
  credential; real secrets belong in a secret manager / n8n credentials.

## Layout

```text
src/webhook_automation.py        Python reference implementation
demo.py                          runnable synthetic demo
examples/synthetic_events.json   synthetic sample events
workflows/n8n-webhook-automation.json
tests/test_webhook_automation.py 15 tests incl. Python↔n8n parity
docs/client-qa.md                honest answers to common client questions
docs/research-notes.md           what was studied and what was changed
```
