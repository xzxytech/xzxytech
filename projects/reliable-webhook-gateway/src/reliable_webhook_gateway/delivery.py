"""Delivery worker: bounded retries, full-jitter backoff, circuit breaker.

Retry policy (the part naive webhook handlers get wrong):
- Retry only what can succeed: network errors, timeouts, 408/425/429/5xx.
- Honour ``Retry-After`` on 429/503 (capped), else full-jitter exponential.
- Other 4xx are permanent: straight to the dead-letter queue.
- A per-downstream circuit breaker stops hammering a dead endpoint;
  events wait in the store instead of burning attempts.
"""
from __future__ import annotations

import json
import logging
import random
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

from .config import Config, Route
from .observability import log_event
from .security import sign
from .store import Event, EventStore

RETRYABLE_STATUSES = frozenset({408, 425, 429})


def is_retryable(status: int) -> bool:
    return status in RETRYABLE_STATUSES or status >= 500


def backoff_delay(
    attempt: int,
    base: float,
    cap: float,
    rng: random.Random | None = None,
) -> float:
    """Full-jitter exponential backoff; attempt is 1-based retry number."""
    ceiling = min(base * (2 ** (attempt - 1)), cap)
    return (rng or random).uniform(0, ceiling)


def parse_retry_after(header: str | None, cap: float) -> float | None:
    if not header:
        return None
    try:
        seconds = float(header.strip())
    except ValueError:
        return None  # HTTP-date form: fall back to backoff
    if seconds < 0:
        return None
    return min(seconds, cap)


@dataclass
class DeliveryOutcome:
    http_status: int | None
    error: str = ""
    retry_after: float | None = None

    @property
    def ok(self) -> bool:
        return self.http_status is not None and 200 <= self.http_status < 300

    @property
    def retryable(self) -> bool:
        if self.http_status is None:  # network error / timeout
            return True
        return is_retryable(self.http_status)


# Transport is injectable so tests never touch the network.
Transport = Callable[[Route, Event, int], DeliveryOutcome]


def http_transport(route: Route, event: Event, attempt_no: int) -> DeliveryOutcome:
    body = json.dumps(event.payload, ensure_ascii=False).encode()
    headers = {
        "Content-Type": "application/json",
        "X-Event-Id": event.event_id,
        "X-Event-Type": event.event_type,
        "X-Event-Source": event.source,
        "X-Delivery-Attempt": str(attempt_no),
        # Lets the downstream deduplicate our at-least-once retries.
        "Idempotency-Key": f"{event.source}:{event.event_id}",
        "User-Agent": "reliable-webhook-gateway/1.0",
    }
    if route.downstream_secret:
        ts = int(time.time())
        headers["X-Webhook-Timestamp"] = str(ts)
        headers["X-Webhook-Signature"] = sign(route.downstream_secret, ts, body)
    request = urllib.request.Request(
        route.downstream_url, data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=route.timeout_seconds) as resp:
            resp.read(65536)
            return DeliveryOutcome(http_status=resp.status)
    except urllib.error.HTTPError as exc:
        exc.read(65536) if hasattr(exc, "read") else None
        return DeliveryOutcome(
            http_status=exc.code,
            error=f"downstream returned HTTP {exc.code}",
            retry_after=parse_retry_after(
                exc.headers.get("Retry-After") if exc.headers else None, cap=3600.0
            ),
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return DeliveryOutcome(http_status=None, error=f"network error: {exc}")


class CircuitBreaker:
    """Per-downstream breaker: open after N consecutive failures."""

    def __init__(self, threshold: int, cooldown_seconds: float):
        self.threshold = max(1, threshold)
        self.cooldown = cooldown_seconds
        self._failures: dict[str, int] = {}
        self._open_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        with self._lock:
            return current >= self._open_until.get(key, 0.0)

    def retry_at(self, key: str) -> float:
        with self._lock:
            return self._open_until.get(key, 0.0)

    def record_success(self, key: str) -> None:
        with self._lock:
            self._failures[key] = 0
            self._open_until.pop(key, None)

    def record_failure(self, key: str, now: float | None = None) -> bool:
        """Return True if this failure opened the circuit."""
        current = time.time() if now is None else now
        with self._lock:
            count = self._failures.get(key, 0) + 1
            self._failures[key] = count
            if count >= self.threshold:
                self._open_until[key] = current + self.cooldown
                self._failures[key] = 0
                return True
            return False


class DeliveryWorker(threading.Thread):
    def __init__(
        self,
        config: Config,
        store: EventStore,
        logger: logging.Logger,
        transport: Transport = http_transport,
        rng: random.Random | None = None,
    ):
        super().__init__(name="delivery-worker", daemon=True)
        self.config = config
        self.store = store
        self.logger = logger
        self.transport = transport
        self.rng = rng or random.Random()
        self.breaker = CircuitBreaker(
            config.circuit_failure_threshold, config.circuit_cooldown_seconds
        )
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                worked = self.process_one()
            except Exception:  # worker must never die silently
                self.logger.exception("worker_error")
                worked = False
            if not worked:
                self._stop_event.wait(self.config.worker_poll_seconds)

    def process_one(self) -> bool:
        """Deliver one due event. Returns False when nothing was due."""
        event = self.store.claim_due()
        if event is None:
            return False
        route = self.config.routes.get(event.source)
        if route is None:  # route removed from config after intake
            self.store.record_attempt(event.id, event.attempts + 1, "dead_letter",
                                      None, "no route configured for source", 0.0)
            self.store.mark_dead_letter(event.id, event.attempts + 1,
                                        "no route configured for source")
            return True

        if not self.breaker.allow(route.downstream_url):
            # Park it without burning an attempt.
            retry_at = max(self.breaker.retry_at(route.downstream_url),
                           time.time() + 0.05)
            self.store.mark_retry(event.id, event.attempts, retry_at,
                                  "circuit open for downstream")
            log_event(self.logger, logging.WARNING, "circuit_open_parked",
                      event_id=event.event_id, source=event.source)
            return True

        attempt_no = event.attempts + 1
        started = time.monotonic()
        outcome = self.transport(route, event, attempt_no)
        duration_ms = (time.monotonic() - started) * 1000

        if outcome.ok:
            self.breaker.record_success(route.downstream_url)
            self.store.record_attempt(event.id, attempt_no, "delivered",
                                      outcome.http_status, "", duration_ms)
            self.store.mark_delivered(event.id, attempt_no)
            log_event(self.logger, logging.INFO, "delivered",
                      event_id=event.event_id, source=event.source,
                      attempt=attempt_no, http_status=outcome.http_status,
                      duration_ms=round(duration_ms, 1))
            return True

        error = outcome.error or f"downstream returned HTTP {outcome.http_status}"
        opened = self.breaker.record_failure(route.downstream_url)
        if opened:
            log_event(self.logger, logging.WARNING, "circuit_opened",
                      downstream=route.downstream_url)

        if outcome.retryable and attempt_no < self.config.max_attempts:
            delay = outcome.retry_after
            if delay is None:
                delay = backoff_delay(attempt_no, self.config.base_delay_seconds,
                                      self.config.max_delay_seconds, self.rng)
            else:
                delay = min(delay, self.config.max_delay_seconds)
            self.store.record_attempt(event.id, attempt_no, "retry_scheduled",
                                      outcome.http_status, error, duration_ms)
            self.store.mark_retry(event.id, attempt_no, time.time() + delay, error)
            log_event(self.logger, logging.WARNING, "retry_scheduled",
                      event_id=event.event_id, source=event.source,
                      attempt=attempt_no, http_status=outcome.http_status,
                      delay_seconds=round(delay, 3), error=error)
        else:
            reason = error if not outcome.retryable else (
                f"exhausted {self.config.max_attempts} attempts; last: {error}")
            self.store.record_attempt(event.id, attempt_no, "dead_letter",
                                      outcome.http_status, reason, duration_ms)
            self.store.mark_dead_letter(event.id, attempt_no, reason)
            log_event(self.logger, logging.ERROR, "dead_letter",
                      event_id=event.event_id, source=event.source,
                      attempt=attempt_no, http_status=outcome.http_status,
                      error=reason)
        return True

    def drain(self, max_rounds: int = 1000) -> int:
        """Synchronously process due events (demo/tests)."""
        count = 0
        for _ in range(max_rounds):
            if not self.process_one():
                break
            count += 1
        return count
