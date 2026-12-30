"""HMAC signing/verification and payload validation.

Signature scheme (Stripe/Standard-Webhooks style):
    X-Webhook-Timestamp: <unix seconds>
    X-Webhook-Signature: sha256=<hex HMAC-SHA256(secret, "<ts>." + raw_body)>
Verification happens over the raw bytes, before any JSON parsing trust,
with a replay window and constant-time comparison.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from datetime import datetime


def sign(secret: str, timestamp: int, raw_body: bytes) -> str:
    msg = f"{timestamp}.".encode() + raw_body
    return "sha256=" + hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify_signature(
    secret: str,
    timestamp_header: str | None,
    raw_body: bytes,
    signature_header: str | None,
    tolerance_seconds: int = 300,
    now: int | None = None,
) -> tuple[bool, str]:
    """Return (ok, reason). Reason is safe to log/return (no secret material)."""
    if not timestamp_header or not signature_header:
        return False, "missing signature headers"
    try:
        timestamp = int(timestamp_header)
    except ValueError:
        return False, "invalid timestamp header"
    current = int(time.time()) if now is None else now
    if abs(current - timestamp) > tolerance_seconds:
        return False, "timestamp outside tolerance window"
    expected = sign(secret, timestamp, raw_body)
    if not hmac.compare_digest(expected, signature_header.strip()):
        return False, "signature mismatch"
    return True, "ok"


def payload_hash(raw_body: bytes) -> str:
    return hashlib.sha256(raw_body).hexdigest()


REQUIRED_FIELDS = ("event_id", "event_type", "occurred_at", "data")


def validate_event(event: object, allowed_event_types: tuple[str, ...] = ()) -> list[str]:
    """Schema validation. Extra fields are preserved, not rejected."""
    if not isinstance(event, dict):
        return ["payload must be a JSON object"]
    errors: list[str] = []
    for name in REQUIRED_FIELDS:
        if name not in event:
            errors.append(f"missing field: {name}")
    if "event_id" in event:
        eid = event["event_id"]
        if not isinstance(eid, str) or not eid.strip():
            errors.append("event_id must be a non-empty string")
        elif len(eid) > 255:
            errors.append("event_id must be <= 255 characters")
    if "event_type" in event:
        etype = event["event_type"]
        if not isinstance(etype, str) or not etype.strip():
            errors.append("event_type must be a non-empty string")
        elif allowed_event_types and etype not in allowed_event_types:
            errors.append(f"event_type not allowed for this source: {etype}")
    if "occurred_at" in event:
        occurred = event["occurred_at"]
        if not isinstance(occurred, str) or not _is_iso8601(occurred):
            errors.append("occurred_at must be an ISO-8601 timestamp string")
    if "data" in event and not isinstance(event["data"], dict):
        errors.append("data must be an object")
    return errors


def _is_iso8601(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False
