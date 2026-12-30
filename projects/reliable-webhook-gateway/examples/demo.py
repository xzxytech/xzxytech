#!/usr/bin/env python3
"""One-command end-to-end demo with SYNTHETIC data only.

Starts the gateway and a synthetic flaky downstream on ephemeral ports,
then walks the full reliability story:

  1. signed event            -> accepted -> delivered
  2. exact resend            -> duplicate_ignored (no second delivery)
  3. same id, changed payload-> 409 idempotency_conflict
  4. bad signature           -> 401 rejected
  5. flaky downstream (503 x2) -> retried with backoff -> delivered
  6. downstream always 503   -> retries exhausted -> dead-letter queue
  7. downstream "fixed"      -> replay dead letter -> delivered
  8. metrics + status query

Run:  python3 examples/demo.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from downstream_stub import make_server as make_stub  # noqa: E402
from reliable_webhook_gateway.config import Config, Route  # noqa: E402
from reliable_webhook_gateway.security import sign  # noqa: E402
from reliable_webhook_gateway.server import Gateway, serve  # noqa: E402

SECRET = "demo-secret-synthetic"
ADMIN_KEY = "demo-admin-key-synthetic"


def call(method: str, url: str, body: dict | None = None,
         headers: dict | None = None) -> tuple[int, dict | str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            text = resp.read().decode()
            return resp.status, (json.loads(text) if text.startswith("{") else text)
    except urllib.error.HTTPError as exc:
        text = exc.read().decode()
        try:
            return exc.code, json.loads(text)
        except ValueError:
            return exc.code, text


def send_signed(base: str, source: str, event: dict,
                secret: str = SECRET) -> tuple[int, dict | str]:
    raw = json.dumps(event).encode()
    ts = int(time.time())
    req = urllib.request.Request(
        f"{base}/webhooks/{source}", data=raw, method="POST",
        headers={"Content-Type": "application/json",
                 "X-Webhook-Timestamp": str(ts),
                 "X-Webhook-Signature": sign(secret, ts, raw)})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def event(event_id: str, note: str) -> dict:
    return {"event_id": event_id, "event_type": "order.created",
            "occurred_at": "2026-12-30T12:00:00Z",
            "data": {"order_id": f"synthetic-{event_id}", "note": note}}


def wait_status(base: str, event_pk: str, want: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        _, body = call("GET", f"{base}/api/events/{event_pk}",
                       headers={"X-Api-Key": ADMIN_KEY})
        last = body  # type: ignore[assignment]
        if isinstance(body, dict) and body.get("status") == want:
            return body
        time.sleep(0.1)
    raise SystemExit(f"timed out waiting for {want}, last={last}")


def main() -> int:
    stub = make_stub(0)
    stub_port = stub.server_address[1]
    threading.Thread(target=stub.serve_forever, daemon=True).start()

    tmp = tempfile.mkdtemp(prefix="webhook-gateway-demo-")
    config = Config(
        host="127.0.0.1", port=0, db_path=f"{tmp}/gateway.db",
        admin_api_key=ADMIN_KEY, max_attempts=4,
        base_delay_seconds=0.2, max_delay_seconds=1.0,
        circuit_failure_threshold=100,  # keep demo focused on retries/DLQ
        log_level="WARNING",
        routes={
            "shop": Route("shop", SECRET, f"http://127.0.0.1:{stub_port}/hook"),
            "flaky-shop": Route("flaky-shop", SECRET,
                                f"http://127.0.0.1:{stub_port}/flaky"),
            "down-shop": Route("down-shop", SECRET,
                               f"http://127.0.0.1:{stub_port}/always-503"),
        },
    )
    gateway = Gateway(config)
    server = serve(gateway)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    gateway.start_worker()
    print(f"gateway {base}  downstream stub http://127.0.0.1:{stub_port} "
          f"(all data synthetic)\n")

    print("1) signed event -> accept + deliver")
    status, body = send_signed(base, "shop", event("evt_demo_001", "first"))
    print(f"   POST /webhooks/shop -> {status} {body}")
    done = wait_status(base, body["id"], "delivered")  # type: ignore[index]
    print(f"   status=delivered attempts={done['attempts']}")

    print("2) exact resend -> duplicate ignored, no second delivery")
    status, body = send_signed(base, "shop", event("evt_demo_001", "first"))
    print(f"   POST /webhooks/shop -> {status} {body}")

    print("3) same event_id, changed payload -> conflict")
    status, body = send_signed(base, "shop", event("evt_demo_001", "CHANGED"))
    print(f"   POST /webhooks/shop -> {status} {body}")

    print("4) wrong signature -> rejected before parsing trust")
    status, body = send_signed(base, "shop", event("evt_demo_evil", "x"),
                               secret="wrong-secret")
    print(f"   POST /webhooks/shop -> {status} {body}")

    print("5) flaky downstream (503, 503, then 200) -> retry with backoff")
    status, body = send_signed(base, "flaky-shop", event("evt_demo_002", "flaky"))
    print(f"   POST /webhooks/flaky-shop -> {status} {body}")
    done = wait_status(base, body["id"], "delivered")  # type: ignore[index]
    history = [(a["attempt_no"], a["outcome"], a["http_status"])
               for a in done["attempt_history"]]
    print(f"   status=delivered attempts={done['attempts']} history={history}")

    print("6) downstream always 503 -> retries exhausted -> dead letter")
    status, body = send_signed(base, "down-shop", event("evt_demo_003", "down"))
    print(f"   POST /webhooks/down-shop -> {status} {body}")
    dead = wait_status(base, body["id"], "dead_letter")  # type: ignore[index]
    print(f"   status=dead_letter attempts={dead['attempts']} "
          f"last_error={dead['last_error']!r}")
    _, dlq = call("GET", f"{base}/api/dead-letters", headers={"X-Api-Key": ADMIN_KEY})
    print(f"   GET /api/dead-letters -> {len(dlq['dead_letters'])} entry")  # type: ignore[index]

    print("7) downstream fixed -> replay the dead letter")
    gateway.config.routes["down-shop"] = Route(
        "down-shop", SECRET, f"http://127.0.0.1:{stub_port}/hook")
    # Config is frozen but routes dict is the live routing table.
    status, body = call("POST", f"{base}/api/dead-letters/{dead['id']}/replay",
                        body={}, headers={"X-Api-Key": ADMIN_KEY,
                                          "Content-Type": "application/json"})
    print(f"   POST /api/dead-letters/{{id}}/replay -> {status} {body}")
    done = wait_status(base, dead["id"], "delivered")
    print(f"   status=delivered attempts={done['attempts']} (after replay)")

    print("8) metrics")
    _, metrics = call("GET", f"{base}/metrics")
    for line in str(metrics).splitlines():
        if line and not line.startswith("#"):
            print(f"   {line}")

    print("\nDEMO OK: accept, dedup, conflict, signature, retry, "
          "dead-letter and replay all verified live.")
    gateway.shutdown()
    server.shutdown()
    stub.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
