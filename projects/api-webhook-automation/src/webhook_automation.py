"""Self-built webhook automation demo (synthetic data only).

Pipeline: verify HMAC -> validate schema -> idempotency claim ->
deliver with bounded exponential backoff -> dead-letter + disabled
alert placeholder -> audit log. Standard library only, no network.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import random
import time
from dataclasses import dataclass, field
from typing import Callable

# --- Shared policy constants (mirrored in the n8n workflow; parity-tested) ---
MAX_ATTEMPTS = 4                 # 1 initial try + 3 retries
BASE_DELAY_SECONDS = 1.0
MAX_DELAY_SECONDS = 30.0
SIGNATURE_TOLERANCE_SECONDS = 300
RETRYABLE_STATUSES = frozenset({408, 425, 429})
REQUIRED_FIELDS = ("event_id", "event_type", "occurred_at", "data")
ALERT_ENABLED = False            # sending/alerting is OFF by default
ALERT_PLACEHOLDER_URL = "https://example.invalid/alert-placeholder"
WEBHOOK_PATH = "demo-webhook-automation"

DEMO_SECRET = "demo-secret-do-not-use-in-production"  # synthetic, not a real credential


def sign(secret: str, timestamp: int, raw_body: bytes) -> str:
    msg = f"{timestamp}.".encode() + raw_body
    return "sha256=" + hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify_signature(secret: str, timestamp: int, raw_body: bytes,
                     header: str, now: int | None = None) -> bool:
    now = int(time.time()) if now is None else now
    if abs(now - timestamp) > SIGNATURE_TOLERANCE_SECONDS:
        return False
    return hmac.compare_digest(sign(secret, timestamp, raw_body), header or "")


def validate_event(event: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(event, dict):
        return ["payload must be a JSON object"]
    for name in REQUIRED_FIELDS:
        if name not in event:
            errors.append(f"missing field: {name}")
    if "event_id" in event and not str(event["event_id"]).strip():
        errors.append("event_id must be non-empty")
    if "data" in event and not isinstance(event["data"], dict):
        errors.append("data must be an object")
    return errors


def is_retryable(status: int) -> bool:
    return status in RETRYABLE_STATUSES or status >= 500


def backoff_delay(attempt: int, rng: random.Random | None = None) -> float:
    """Full-jitter exponential backoff; attempt is 1-based retry number."""
    ceiling = min(BASE_DELAY_SECONDS * (2 ** (attempt - 1)), MAX_DELAY_SECONDS)
    return (rng or random).uniform(0, ceiling)


@dataclass
class Result:
    status: str            # delivered|duplicate|conflict|rejected|dead_letter
    event_id: str | None
    attempts: int = 0
    delays: list[float] = field(default_factory=list)
    detail: str = ""


class WebhookProcessor:
    """In-memory demo processor. Production would swap the dicts for a
    database unique constraint + durable queue (see README limits)."""

    def __init__(self, secret: str = DEMO_SECRET,
                 downstream: Callable[[dict], int] | None = None,
                 sleep: Callable[[float], None] = lambda s: None,
                 rng: random.Random | None = None,
                 alert_enabled: bool = ALERT_ENABLED):
        self.secret = secret
        self.downstream = downstream or (lambda event: 200)
        self.sleep = sleep
        self.rng = rng or random.Random(42)
        self.alert_enabled = alert_enabled
        self.seen: dict[str, str] = {}       # event_id -> payload hash
        self.audit: list[dict] = []
        self.dead_letters: list[dict] = []
        self.alerts_would_send: list[dict] = []

    def _log(self, action: str, event_id: str | None, **extra) -> None:
        self.audit.append({"action": action, "event_id": event_id, **extra})

    def _alert(self, event_id: str | None, reason: str) -> None:
        # Placeholder only: never sends unless explicitly enabled by owner,
        # and even then this demo has no real endpoint wired up.
        record = {"event_id": event_id, "reason": reason,
                  "url": ALERT_PLACEHOLDER_URL, "enabled": self.alert_enabled}
        self.alerts_would_send.append(record)
        self._log("alert_placeholder", event_id, reason=reason,
                  enabled=self.alert_enabled)

    def process(self, raw_body: bytes, signature: str, timestamp: int,
                now: int | None = None) -> Result:
        if not verify_signature(self.secret, timestamp, raw_body, signature, now):
            self._log("rejected_signature", None)
            return Result("rejected", None, detail="invalid or stale signature")
        try:
            event = json.loads(raw_body)
        except (ValueError, UnicodeDecodeError):
            self._log("rejected_json", None)
            return Result("rejected", None, detail="body is not valid JSON")
        errors = validate_event(event)
        if errors:
            self._log("rejected_schema", event.get("event_id"), errors=errors)
            return Result("rejected", event.get("event_id"), detail="; ".join(errors))

        event_id = str(event["event_id"])
        payload_hash = hashlib.sha256(raw_body).hexdigest()
        # Claim the idempotency key BEFORE the side effect.
        if event_id in self.seen:
            if self.seen[event_id] == payload_hash:
                self._log("duplicate_ignored", event_id)
                return Result("duplicate", event_id, detail="already processed")
            self._log("conflict", event_id)
            return Result("conflict", event_id,
                          detail="same event_id, different payload")
        self.seen[event_id] = payload_hash
        self._log("accepted", event_id, event_type=event["event_type"])

        delays: list[float] = []
        last_status = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            last_status = self.downstream(event)
            self._log("delivery_attempt", event_id, attempt=attempt,
                      downstream_status=last_status)
            if 200 <= last_status < 300:
                self._log("delivered", event_id, attempts=attempt)
                return Result("delivered", event_id, attempt, delays)
            if not is_retryable(last_status):
                break  # permanent failure: do not waste retries
            if attempt < MAX_ATTEMPTS:
                delay = backoff_delay(attempt, self.rng)
                delays.append(round(delay, 3))
                self.sleep(delay)

        self.dead_letters.append({"event": event, "last_status": last_status})
        self._log("dead_letter", event_id, last_status=last_status)
        self._alert(event_id, f"delivery failed, last_status={last_status}")
        return Result("dead_letter", event_id, attempt, delays,
                      detail=f"last downstream status {last_status}")
