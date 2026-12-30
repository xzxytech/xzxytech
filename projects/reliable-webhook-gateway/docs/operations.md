# Operations runbook

## Deploy
```bash
cp .env.example .env   # set real secrets; keep .env out of git
docker compose up --build -d
curl http://127.0.0.1:8080/healthz
```
Put the gateway behind your TLS terminator / reverse proxy. Webhook
senders should only reach `/webhooks/*`; restrict `/api/*` and `/metrics`
to your network or admin tooling.

## Day-to-day checks
- `GET /readyz` — process up **and** database reachable.
- `GET /metrics` — Prometheus gauges per status + attempt counter.
  Alert on `webhook_events{status="dead_letter"} > 0` and on a growing
  `retry_scheduled` backlog.
- Logs are one JSON object per line (`accepted`, `delivered`,
  `retry_scheduled`, `dead_letter`, `duplicate_ignored`,
  `rejected_signature`, `circuit_opened`, …). Ship them anywhere that
  parses JSON.

## When events dead-letter
1. `GET /api/dead-letters` (with `X-Api-Key`) — see `last_error`.
2. `GET /api/events/{id}` — full payload + per-attempt history.
3. Fix the downstream (or the payload producer).
4. `POST /api/dead-letters/{id}/replay` — redelivery with a fresh
   attempt budget. The downstream receives the same `Idempotency-Key`,
   so a replay after a partially-applied first delivery is safe for a
   correctly deduplicating receiver.

## Failure behaviour
- Gateway restart: pending/retrying events resume from SQLite;
  mid-delivery rows are re-queued automatically.
- Downstream down: retries back off with jitter, the circuit breaker
  parks events, intake keeps accepting (senders get fast `202`s).
- Sender floods/duplicates: per-source rate limit (`429`), duplicates
  answered from the dedup index without downstream calls.
- Bad signatures / stale timestamps: `401`, logged with reason, body
  never trusted or stored.

## Tuning
- `MAX_ATTEMPTS`, `BASE_DELAY_SECONDS`, `MAX_DELAY_SECONDS` — retry
  budget. Defaults (5 attempts, 1s→300s cap) suit internal APIs; for
  payment-grade events raise the cap so retries span hours.
- `CIRCUIT_FAILURE_THRESHOLD` / `CIRCUIT_COOLDOWN_SECONDS` — how fast a
  dead downstream stops consuming attempts.
- `MAX_BODY_BYTES`, `RATE_LIMIT_PER_MINUTE` — intake guardrails.

## Backup
The SQLite file at `DB_PATH` is the whole state (events, attempts,
dedup index). Snapshot it with your normal volume backup; WAL mode
means copying the `.db`, `.db-wal`, `.db-shm` trio or using
`sqlite3 .backup` while running.
