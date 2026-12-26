"""Run the synthetic demo: python3 demo.py  (no network, no real data)."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
from webhook_automation import WebhookProcessor, sign, DEMO_SECRET  # noqa: E402

events = json.loads((Path(__file__).parent / "examples" / "synthetic_events.json").read_text())
now = int(time.time())

# Downstream script: evt_001 ok; evt_002 fails 503 twice then ok; evt_003 always 503.
calls = {}
def downstream(event):
    eid = event["event_id"]
    calls[eid] = calls.get(eid, 0) + 1
    if eid == "evt_demo_002" and calls[eid] <= 2:
        return 503
    if eid == "evt_demo_003":
        return 503
    return 200

p = WebhookProcessor(downstream=downstream)

def send(event, secret=DEMO_SECRET, ts=now):
    raw = json.dumps(event, sort_keys=True).encode()
    return p.process(raw, sign(secret, ts, raw), ts, now=now)

for e in events:
    r = send(e)
    print(f"{r.event_id}: {r.status} attempts={r.attempts} delays={r.delays} {r.detail}".rstrip())

print("duplicate resend of evt_demo_001 ->", send(events[0]).status)
bad = dict(events[0]); bad["data"] = {"order_id": "ord_demo_CHANGED"}
print("same id, changed payload      ->", send(bad).status)
print("wrong signature               ->", send(events[1], secret="wrong").status)
print(f"audit entries: {len(p.audit)} | dead_letters: {len(p.dead_letters)} | "
      f"alerts actually sent: 0 (placeholder, enabled={p.alert_enabled}, "
      f"would-send records: {len(p.alerts_would_send)})")
print("audit trail:")
for row in p.audit:
    print(" ", json.dumps(row, sort_keys=True))
