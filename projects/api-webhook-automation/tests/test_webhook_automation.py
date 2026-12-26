import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
import webhook_automation as wa  # noqa: E402

NOW = 1_700_000_000
EVENT = {"event_id": "evt_t1", "event_type": "order.created",
         "occurred_at": "2026-01-01T10:00:00Z", "data": {"order_id": "ord_t1"}}


def send(p, event=EVENT, secret=wa.DEMO_SECRET, ts=NOW):
    raw = json.dumps(event, sort_keys=True).encode()
    return p.process(raw, wa.sign(secret, ts, raw), ts, now=NOW)


class TestProcessor(unittest.TestCase):
    def test_valid_event_delivered(self):
        r = send(wa.WebhookProcessor())
        self.assertEqual((r.status, r.attempts), ("delivered", 1))

    def test_bad_signature_rejected(self):
        self.assertEqual(send(wa.WebhookProcessor(), secret="nope").status, "rejected")

    def test_stale_timestamp_rejected(self):
        p = wa.WebhookProcessor()
        raw = json.dumps(EVENT, sort_keys=True).encode()
        old = NOW - wa.SIGNATURE_TOLERANCE_SECONDS - 1
        r = p.process(raw, wa.sign(wa.DEMO_SECRET, old, raw), old, now=NOW)
        self.assertEqual(r.status, "rejected")

    def test_missing_field_rejected(self):
        bad = {k: v for k, v in EVENT.items() if k != "data"}
        self.assertEqual(send(wa.WebhookProcessor(), bad).status, "rejected")

    def test_duplicate_ignored_no_second_side_effect(self):
        calls = []
        p = wa.WebhookProcessor(downstream=lambda e: calls.append(1) or 200)
        send(p)
        self.assertEqual(send(p).status, "duplicate")
        self.assertEqual(len(calls), 1)

    def test_same_id_different_payload_conflict(self):
        p = wa.WebhookProcessor()
        send(p)
        changed = dict(EVENT, data={"order_id": "ord_OTHER"})
        self.assertEqual(send(p, changed).status, "conflict")

    def test_retryable_then_success(self):
        seq = iter([503, 503, 200])
        p = wa.WebhookProcessor(downstream=lambda e: next(seq))
        r = send(p)
        self.assertEqual((r.status, r.attempts), ("delivered", 3))
        self.assertEqual(len(r.delays), 2)

    def test_permanent_failure_not_retried_dead_lettered(self):
        p = wa.WebhookProcessor(downstream=lambda e: 422)
        r = send(p)
        self.assertEqual((r.status, r.attempts), ("dead_letter", 1))
        self.assertEqual(len(p.dead_letters), 1)

    def test_exhausted_retries_dead_letter_and_alert_placeholder_off(self):
        p = wa.WebhookProcessor(downstream=lambda e: 503)
        r = send(p)
        self.assertEqual((r.status, r.attempts), ("dead_letter", wa.MAX_ATTEMPTS))
        self.assertFalse(p.alert_enabled)
        self.assertEqual(len(p.alerts_would_send), 1)
        self.assertIn("example.invalid", p.alerts_would_send[0]["url"])

    def test_backoff_ceiling_capped(self):
        import random
        for attempt in range(1, 10):
            self.assertLessEqual(wa.backoff_delay(attempt, random.Random(1)),
                                 wa.MAX_DELAY_SECONDS)

    def test_audit_trail_recorded(self):
        p = wa.WebhookProcessor()
        send(p); send(p)
        actions = [a["action"] for a in p.audit]
        self.assertIn("accepted", actions)
        self.assertIn("delivered", actions)
        self.assertIn("duplicate_ignored", actions)


class TestN8nParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wf = json.loads((ROOT / "workflows" / "n8n-webhook-automation.json").read_text())
        cls.nodes = {n["name"]: n for n in cls.wf["nodes"]}
        cls.code = "\n".join(n["parameters"].get("jsCode", "") for n in cls.wf["nodes"])

    def test_workflow_inactive_and_webhook_path_matches(self):
        self.assertFalse(self.wf["active"])
        hook = self.nodes["Webhook Trigger"]
        self.assertEqual(hook["parameters"]["path"], wa.WEBHOOK_PATH)

    def test_policy_constants_match_python(self):
        def grab(name):
            return re.search(rf"const {name} = ([^;]+);", self.code).group(1).strip()
        self.assertEqual(int(grab("MAX_ATTEMPTS")), wa.MAX_ATTEMPTS)
        self.assertEqual(float(grab("BASE_DELAY_SECONDS")), wa.BASE_DELAY_SECONDS)
        self.assertEqual(float(grab("MAX_DELAY_SECONDS")), wa.MAX_DELAY_SECONDS)
        self.assertEqual(int(grab("SIGNATURE_TOLERANCE_SECONDS")),
                         wa.SIGNATURE_TOLERANCE_SECONDS)
        self.assertEqual(grab("ALERT_ENABLED"), "false")
        self.assertFalse(wa.ALERT_ENABLED)
        self.assertIn(wa.ALERT_PLACEHOLDER_URL, self.code)
        for f in wa.REQUIRED_FIELDS:
            self.assertIn(f"'{f}'", self.code)

    def test_sending_nodes_disabled_with_placeholder_urls(self):
        sending = [n for n in self.wf["nodes"]
                   if n["type"] == "n8n-nodes-base.httpRequest"]
        self.assertGreaterEqual(len(sending), 2)
        for n in sending:
            self.assertTrue(n.get("disabled"), n["name"])
            self.assertIn("example.invalid", n["parameters"]["url"])

    def test_key_nodes_present(self):
        for name in ["Webhook Trigger", "Validate Event", "Idempotency Claim",
                     "Retry Policy", "Audit Log", "Respond"]:
            self.assertIn(name, self.nodes)


if __name__ == "__main__":
    unittest.main()
