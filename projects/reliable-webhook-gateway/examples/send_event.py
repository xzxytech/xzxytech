#!/usr/bin/env python3
"""Send one signed SYNTHETIC event to a running gateway.

Usage:
    python3 examples/send_event.py [gateway_base] [source] [secret]
Defaults match docker-compose.yml: http://127.0.0.1:8080 demo demo-secret-change-me
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from reliable_webhook_gateway.security import sign  # noqa: E402


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
    source = sys.argv[2] if len(sys.argv) > 2 else "demo"
    secret = sys.argv[3] if len(sys.argv) > 3 else "demo-secret-change-me"
    event = {
        "event_id": f"evt_synthetic_{uuid.uuid4().hex[:12]}",
        "event_type": "order.created",
        "occurred_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "data": {"order_id": "synthetic-1001", "amount": 42.0, "currency": "USD"},
    }
    raw = json.dumps(event).encode()
    ts = int(time.time())
    req = urllib.request.Request(
        f"{base}/webhooks/{source}", data=raw, method="POST",
        headers={"Content-Type": "application/json",
                 "X-Webhook-Timestamp": str(ts),
                 "X-Webhook-Signature": sign(secret, ts, raw)})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            print(resp.status, resp.read().decode())
    except urllib.error.HTTPError as exc:
        print(exc.code, exc.read().decode())
        return 1
    print("Check status:  curl -H 'X-Api-Key: <your ADMIN_API_KEY>' "
          f"{base}/api/events")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
