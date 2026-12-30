# Reliable Webhook Gateway

**Stop losing webhooks.** A self-hosted gateway that receives signed
webhooks, deduplicates them durably, retries with backoff when your
downstream flakes, and parks exhausted events in a replayable
dead-letter queue — so a duplicate, a timeout, or a 3 a.m. deploy never
becomes a missing order or a double charge.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Dependencies: zero](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#why-zero-dependencies)
[![Tests: 40 passing](https://img.shields.io/badge/tests-40%20passing-brightgreen.svg)](#testing)
<!-- After publishing, add the CI badge:
[![CI](https://github.com/OWNER/reliable-webhook-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/reliable-webhook-gateway/actions/workflows/ci.yml)
-->

```bash
docker compose up --build          # gateway :8080 + synthetic downstream :9000
python3 examples/send_event.py     # send one signed synthetic event
python3 examples/demo.py           # or: full reliability story, no Docker needed
```

No Docker? It's pure Python standard library:

```bash
PYTHONPATH=src python3 -m reliable_webhook_gateway
```

## The problem

Webhook senders deliver **at least once**: they retry on timeouts and
5xx, so the same event arrives twice. Downstream APIs fail transiently.
And a payload that fails silently becomes a missing order, a duplicate
email, or an un-updated account — discovered days later by a customer.

A naive `webhook → do the thing` handler has no defence against any of
that. Hosted platforms (Svix, Hookdeck, Convoy) solve it well, but
sometimes you need the reliability layer **inside your own network, in
one small auditable service you control**. That's this.

## What it does

| Failure | Gateway behaviour |
|---|---|
| Forged / replayed request | HMAC-SHA256 verified over the raw body + timestamp window, constant-time compare → `401` before any parsing trust |
| Same event sent twice | Durable dedup on `(source, event_id)` (DB unique constraint, survives restarts) → `200 duplicate_ignored`, **no second delivery** |
| Same `event_id`, different payload | `409 idempotency_conflict` — surfaced, never silently merged |
| Downstream `503` / timeout / network error | Retried with capped full-jitter exponential backoff; `Retry-After` honoured |
| Downstream `400` (permanent) | No pointless retries → straight to dead-letter queue |
| Retries exhausted | Dead-lettered with full payload + attempt history; one API call replays it after you fix the downstream |
| Downstream completely down | Per-downstream circuit breaker parks events instead of burning their attempt budget; intake keeps accepting |
| Gateway restarts mid-delivery | State in SQLite (WAL); in-flight events are re-queued automatically |
| Sender floods you | Per-source rate limit, payload-size cap, schema validation, per-source event-type allowlists |
| "What happened to event X?" | Status API with per-attempt history, Prometheus `/metrics`, structured JSON logs (payloads/secrets never logged) |

Downstream deliveries carry `Idempotency-Key: source:event_id`,
`X-Delivery-Attempt`, and optional HMAC signing, so receivers can
deduplicate the at-least-once retries safely.

## Demo output (real run, synthetic data)

`python3 examples/demo.py` starts the gateway plus a flaky synthetic
downstream and walks the whole story live:

```text
1) signed event -> accept + deliver
   POST /webhooks/shop -> 202 {'status': 'accepted', 'event_id': 'evt_demo_001', ...}
   status=delivered attempts=1
2) exact resend -> duplicate ignored, no second delivery
   POST /webhooks/shop -> 200 {'status': 'duplicate_ignored', ...}
3) same event_id, changed payload -> conflict
   POST /webhooks/shop -> 409 {'error': {'code': 'idempotency_conflict', ...}}
4) wrong signature -> rejected before parsing trust
   POST /webhooks/shop -> 401 {'error': {'code': 'invalid_signature', ...}}
5) flaky downstream (503, 503, then 200) -> retry with backoff
   status=delivered attempts=3 history=[(1, 'retry_scheduled', 503),
                                        (2, 'retry_scheduled', 503),
                                        (3, 'delivered', 200)]
6) downstream always 503 -> retries exhausted -> dead letter
   status=dead_letter attempts=4 last_error='exhausted 4 attempts; last: ...503'
7) downstream fixed -> replay the dead letter
   POST /api/dead-letters/{id}/replay -> 202 {'status': 'replay_queued', ...}
   status=delivered attempts=1 (after replay)
8) metrics
   webhook_events{status="delivered"} 3
   webhook_delivery_attempts_total 9
```

## How it works

```mermaid
flowchart LR
    S[Sender<br/>Stripe / Shopify / your app] -->|POST /webhooks/source<br/>HMAC + timestamp| G[Gateway intake]
    G --> V{Verify signature<br/>+ schema + rate limit}
    V -- invalid --> R[401 / 400 / 429<br/>logged, never stored]
    V -- ok --> C{Claim source+event_id<br/>DB unique constraint}
    C -- duplicate --> D[200 duplicate_ignored]
    C -- conflict --> X[409]
    C -- new --> Q[(SQLite store<br/>pending)]
    Q --> W[Delivery worker]
    W -->|POST + Idempotency-Key| A[Your downstream API]
    A -- 2xx --> OK[delivered]
    A -- 408/429/5xx/timeout --> B{Attempts left?}
    B -- yes --> Q2[retry_scheduled<br/>jittered backoff] --> W
    B -- no --> DLQ[dead_letter]
    A -- other 4xx --> DLQ
    DLQ -->|POST /api/dead-letters/id/replay| Q
    W -. circuit breaker .-> W
```

Intake is fast and durable: verify → claim → persist → `202`. Delivery
happens asynchronously, so a slow downstream never makes senders time
out and retry-storm you.

## API

### Intake
`POST /webhooks/{source}` with headers:

```http
Content-Type: application/json
X-Webhook-Timestamp: 1760000000
X-Webhook-Signature: sha256=<hex HMAC-SHA256(secret, "<timestamp>." + raw_body)>
```

```json
{
  "event_id": "evt_123",
  "event_type": "order.created",
  "occurred_at": "2026-12-30T12:00:00Z",
  "data": { "order_id": "1001", "amount": 42.0 }
}
```

Responses: `202 accepted` · `200 duplicate_ignored` ·
`409 idempotency_conflict` · `401 invalid_signature` ·
`400 validation_failed` · `413 payload_too_large` · `429 rate_limited` ·
`404 unknown_source`. Extra fields are preserved and forwarded as-is.

Signing in Python:

```python
import hashlib, hmac, json, time
raw = json.dumps(event).encode()
ts = int(time.time())
sig = "sha256=" + hmac.new(secret.encode(), f"{ts}.".encode() + raw,
                           hashlib.sha256).hexdigest()
headers = {"Content-Type": "application/json",
           "X-Webhook-Timestamp": str(ts), "X-Webhook-Signature": sig}
```

### Operations (require `X-Api-Key: $ADMIN_API_KEY`)

| Endpoint | Purpose |
|---|---|
| `GET /healthz` · `GET /readyz` | Liveness / readiness (DB reachable) |
| `GET /metrics` | Prometheus text: events by status, attempt counter |
| `GET /api/events?status=&source=&limit=` | List events |
| `GET /api/events/{id}` | One event: payload + full attempt history |
| `GET /api/dead-letters` | Dead-letter queue |
| `POST /api/dead-letters/{id}/replay` | Redeliver a dead letter |

Admin endpoints return `503` when `ADMIN_API_KEY` is unset — off by
default, never silently open.

## Configuration

Everything is environment variables (see [`.env.example`](.env.example)).
Multiple sources via a routes file
([`examples/routes.example.json`](examples/routes.example.json)) or
`ROUTES_JSON`; a single-source quick start via `WEBHOOK_SECRET` +
`DOWNSTREAM_URL`.

| Variable | Default | Meaning |
|---|---|---|
| `PORT` / `HOST` | `8080` / `0.0.0.0` | Listen address |
| `DB_PATH` | `data/gateway.db` | SQLite state file |
| `ADMIN_API_KEY` | *(unset = admin off)* | Key for `/api/*` |
| `ROUTES_FILE` / `ROUTES_JSON` | — | source → secret/downstream mapping |
| `MAX_ATTEMPTS` | `5` | Delivery attempts before dead-letter |
| `BASE_DELAY_SECONDS` / `MAX_DELAY_SECONDS` | `1` / `300` | Backoff base and cap |
| `SIGNATURE_TOLERANCE_SECONDS` | `300` | Replay window |
| `MAX_BODY_BYTES` | `1048576` | Intake size cap |
| `RATE_LIMIT_PER_MINUTE` | `600` | Per-source intake limit |
| `CIRCUIT_FAILURE_THRESHOLD` / `CIRCUIT_COOLDOWN_SECONDS` | `5` / `60` | Circuit breaker |

## Why zero dependencies?

The whole service is Python's standard library (`http.server`,
`sqlite3`, `hmac`, `urllib`). That means: nothing to install, no
supply-chain surprises, a Docker image that builds in seconds, and a
codebase (~1,100 lines) one engineer can audit end to end. The
reliability semantics — dedup, retry policy, dead letters, replay —
are the product; a framework would add weight, not correctness.

## Honest scope

- **Self-built open-source project**, developed and tested against
  synthetic senders/downstreams. It is not a client case study and
  carries no production traffic claims.
- **Single process by design.** SQLite + one worker suits internal
  integrations and small-to-mid volume. For multi-instance or
  high-throughput use, swap the store for Postgres and the poll loop
  for a queue — the state machine and API are built to survive that
  swap. See [`docs/design-decisions.md`](docs/design-decisions.md).
- **At-least-once, not exactly-once** (that doesn't exist over HTTP).
  Receivers should deduplicate on `Idempotency-Key`. Ordering is not
  guaranteed; use `occurred_at`.
- Put it behind TLS. Restrict `/api/*` and `/metrics` to your network.

Compared with hosted webhook platforms (Svix / Hookdeck / Convoy): they
add dashboards, multi-tenancy, and managed scale. This is the small,
self-hosted, read-it-in-an-afternoon alternative for teams who want the
reliability layer under their own roof.

## Testing

```bash
python3 -m unittest discover -s tests -v
# Ran 40 tests — OK
```

Unit tests cover signature verification, schema validation, retry
policy, backoff/`Retry-After`, and the circuit breaker. Store tests
cover dedup/conflict, restart persistence, and crash recovery.
Integration tests run real HTTP against a scripted flaky downstream:
happy path, duplicate suppression, conflict, permanent-4xx handling,
retry exhaustion → dead letter → replay, admin auth, size caps.
CI runs the suite + demo on Python 3.10/3.11/3.12.

## Project layout

```text
src/reliable_webhook_gateway/
  config.py         env config + routes (secrets never in code)
  security.py       HMAC sign/verify, schema validation
  store.py          SQLite event store, dedup, state machine, DLQ
  delivery.py       worker: retries, backoff, circuit breaker
  server.py         HTTP API: intake, status, replay, metrics, health
  observability.py  structured JSON logging
examples/           demo.py (full story), downstream_stub.py, send_event.py
tests/              40 unit + integration tests
docs/               design-decisions.md, operations.md (runbook)
Dockerfile · docker-compose.yml · .env.example · Makefile
```

## Roadmap

Postgres store backend · secret rotation · per-route rate limits ·
`Retry-After` HTTP-date parsing · read-only status page · outbound
fan-out to multiple downstreams per source. Contributions welcome —
see [`CONTRIBUTING.md`](CONTRIBUTING.md).

## License

[MIT](LICENSE). If this saves you a lost-webhook incident, a star helps
other engineers find it.
