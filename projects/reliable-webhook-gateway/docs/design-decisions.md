# Design decisions

Why the gateway is built the way it is — and what it deliberately is not.

## 1. Claim before side effect
The `(source, event_id)` pair is inserted under a database `UNIQUE`
constraint **before** any downstream call. A sender retry therefore can
never re-run the side effect: it gets `200 duplicate_ignored`. The same
`event_id` with a *different* payload hash is a `409` conflict, surfaced
instead of silently merged — that pattern usually means a producer bug.

## 2. Verify before parsing trust
HMAC-SHA256 is checked over `"<timestamp>." + raw_body` with a replay
window and constant-time comparison, before the JSON is trusted. This
mirrors the Stripe / Standard Webhooks shape so existing senders can
adapt with a few lines.

## 3. Retry only what can succeed
Network errors, timeouts and `408/425/429/5xx` retry with capped
full-jitter exponential backoff; `Retry-After` wins when present. Other
`4xx` responses are permanent — retrying a `400` only delays the dead
letter and pollutes logs. This is the single most common reliability bug
in hand-rolled webhook handlers.

## 4. Dead letters are a queue, not a log line
Exhausted events keep their full payload and attempt history and can be
replayed with one API call after the downstream is fixed. Nothing is
dropped silently: every state transition is in the store and in the
structured log.

## 5. Circuit breaker per downstream
After N consecutive failures the gateway parks events instead of burning
their attempt budget against a dead endpoint. Attempts resume after the
cooldown. One broken downstream cannot head-of-line block intake.

## 6. SQLite + standard library only
Zero third-party dependencies means `docker compose up` or a bare
`python3 -m` just works, the supply-chain surface is the Python stdlib,
and the whole system is auditable in an afternoon. SQLite (WAL) gives
durable dedup and crash recovery (`delivering` rows are re-queued on
restart) for single-process deployments.

**Trade-off, stated plainly:** this is a single-process design. For
multi-instance/high-throughput deployments, swap the store for Postgres
(`UNIQUE` constraint + `SELECT ... FOR UPDATE SKIP LOCKED`) and the
worker poll for a real queue. The state machine and API stay the same.

## 7. At-least-once, honestly
Exactly-once delivery over HTTP does not exist. The gateway guarantees
at-least-once delivery plus an `Idempotency-Key: source:event_id` header
(and optional downstream HMAC signing) so the receiver can deduplicate.
Ordering is not guaranteed; events carry `occurred_at` for that reason.

## 8. Admin API is off unless keyed
`/api/*` returns `503` when `ADMIN_API_KEY` is unset rather than running
open. Payloads and secrets are never written to logs.
