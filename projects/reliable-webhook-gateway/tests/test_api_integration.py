"""Integration tests over real HTTP sockets with a scripted downstream.

No external network: both servers bind ephemeral localhost ports.
"""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "examples"))

from downstream_stub import make_server as make_stub  # noqa: E402
from reliable_webhook_gateway.config import Config, Route, config_from_env  # noqa: E402
from reliable_webhook_gateway.security import sign  # noqa: E402
from reliable_webhook_gateway.server import Gateway, serve  # noqa: E402

SECRET = "test-secret"
ADMIN = "test-admin-key"


def http(method, url, body=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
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


class GatewayIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stub = make_stub(0)
        cls.stub_port = cls.stub.server_address[1]
        threading.Thread(target=cls.stub.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.stub.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        config = Config(
            host="127.0.0.1", port=0, db_path=f"{self.tmp}/gw.db",
            admin_api_key=ADMIN, max_attempts=3,
            base_delay_seconds=0.05, max_delay_seconds=0.2,
            circuit_failure_threshold=100, log_level="CRITICAL",
            max_body_bytes=4096, rate_limit_per_minute=1000,
            routes={
                "shop": Route("shop", SECRET, f"http://127.0.0.1:{self.stub_port}/hook"),
                "flaky": Route("flaky", SECRET, f"http://127.0.0.1:{self.stub_port}/flaky"),
                "down": Route("down", SECRET, f"http://127.0.0.1:{self.stub_port}/always-503"),
                "perm": Route("perm", SECRET, f"http://127.0.0.1:{self.stub_port}/bad-request"),
            },
        )
        self.gateway = Gateway(config)
        self.server = serve(self.gateway)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.gateway.start_worker()
        self.counter = 0

    def tearDown(self):
        self.gateway.shutdown()
        self.server.shutdown()
        self.server.server_close()

    # helpers -------------------------------------------------------------
    def send(self, source, event=None, secret=SECRET, content_type="application/json"):
        self.counter += 1
        event = event or {
            "event_id": f"evt_{self.counter}_{time.time_ns()}",
            "event_type": "order.created",
            "occurred_at": "2026-12-30T12:00:00Z",
            "data": {"n": self.counter},
        }
        raw = json.dumps(event).encode()
        ts = int(time.time())
        return http("POST", f"{self.base}/webhooks/{source}", raw=raw, headers={
            "Content-Type": content_type,
            "X-Webhook-Timestamp": str(ts),
            "X-Webhook-Signature": sign(secret, ts, raw),
        }), event

    def wait_status(self, event_pk, want, timeout=10.0):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            _, body = http("GET", f"{self.base}/api/events/{event_pk}",
                           headers={"X-Api-Key": ADMIN})
            last = body
            if isinstance(body, dict) and body.get("status") == want:
                return body
            time.sleep(0.05)
        self.fail(f"event {event_pk} never reached {want}; last={last}")

    # tests ---------------------------------------------------------------
    def test_health_ready_metrics(self):
        self.assertEqual(http("GET", f"{self.base}/healthz")[0], 200)
        self.assertEqual(http("GET", f"{self.base}/readyz")[0], 200)
        status, metrics = http("GET", f"{self.base}/metrics")
        self.assertEqual(status, 200)
        self.assertIn("webhook_events", metrics)

    def test_happy_path_delivery(self):
        (status, body), _ = self.send("shop")
        self.assertEqual(status, 202)
        done = self.wait_status(body["id"], "delivered")
        self.assertEqual(done["attempts"], 1)

    def test_duplicate_not_redelivered(self):
        event = {"event_id": f"dup_{time.time_ns()}", "event_type": "order.created",
                 "occurred_at": "2026-12-30T12:00:00Z", "data": {}}
        (s1, b1), _ = self.send("shop", event)
        self.wait_status(b1["id"], "delivered")
        (s2, b2), _ = self.send("shop", event)
        self.assertEqual((s1, s2), (202, 200))
        self.assertEqual(b2["status"], "duplicate_ignored")
        _, detail = http("GET", f"{self.base}/api/events/{b1['id']}",
                         headers={"X-Api-Key": ADMIN})
        self.assertEqual(detail["attempts"], 1)  # still exactly one delivery

    def test_conflict_on_changed_payload(self):
        event = {"event_id": f"conf_{time.time_ns()}", "event_type": "order.created",
                 "occurred_at": "2026-12-30T12:00:00Z", "data": {"v": 1}}
        self.send("shop", event)
        changed = dict(event, data={"v": 2})
        (status, body), _ = self.send("shop", changed)
        self.assertEqual(status, 409)
        self.assertEqual(body["error"]["code"], "idempotency_conflict")

    def test_bad_signature_and_unknown_source(self):
        (status, _), _ = self.send("shop", secret="wrong")
        self.assertEqual(status, 401)
        (status, _), _ = self.send("nope")
        self.assertEqual(status, 404)

    def test_schema_validation_and_media_type(self):
        (status, body), _ = self.send("shop", {"event_id": "x"})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "validation_failed")
        (status, _), _ = self.send("shop", content_type="text/plain")
        self.assertEqual(status, 415)

    def test_payload_too_large(self):
        big = {"event_id": "big", "event_type": "order.created",
               "occurred_at": "2026-12-30T12:00:00Z",
               "data": {"blob": "x" * 5000}}
        (status, _), _ = self.send("shop", big)
        self.assertEqual(status, 413)

    def test_flaky_downstream_recovers_via_retries(self):
        (status, body), _ = self.send("flaky")
        self.assertEqual(status, 202)
        done = self.wait_status(body["id"], "delivered")
        self.assertEqual(done["attempts"], 3)  # 503, 503, 200
        outcomes = [a["outcome"] for a in done["attempt_history"]]
        self.assertEqual(outcomes, ["retry_scheduled", "retry_scheduled", "delivered"])

    def test_permanent_4xx_goes_straight_to_dead_letter(self):
        (status, body), _ = self.send("perm")
        done = self.wait_status(body["id"], "dead_letter")
        self.assertEqual(done["attempts"], 1)  # no pointless retries on 400

    def test_exhausted_retries_dead_letter_then_replay(self):
        (status, body), _ = self.send("down")
        dead = self.wait_status(body["id"], "dead_letter")
        self.assertEqual(dead["attempts"], 3)  # max_attempts
        _, dlq = http("GET", f"{self.base}/api/dead-letters",
                      headers={"X-Api-Key": ADMIN})
        self.assertEqual(len(dlq["dead_letters"]), 1)
        # "Fix" the downstream, then replay.
        self.gateway.config.routes["down"] = Route(
            "down", SECRET, f"http://127.0.0.1:{self.stub_port}/hook")
        status, _ = http("POST", f"{self.base}/api/dead-letters/{body['id']}/replay",
                         body={}, headers={"X-Api-Key": ADMIN,
                                           "Content-Type": "application/json"})
        self.assertEqual(status, 202)
        done = self.wait_status(body["id"], "delivered")
        self.assertEqual(done["attempts"], 1)

    def test_admin_auth_required(self):
        self.assertEqual(http("GET", f"{self.base}/api/events")[0], 401)
        self.assertEqual(http("GET", f"{self.base}/api/events",
                              headers={"X-Api-Key": "wrong"})[0], 401)
        self.assertEqual(http("GET", f"{self.base}/api/events",
                              headers={"X-Api-Key": ADMIN})[0], 200)

    def test_replay_rejects_non_dead_letter(self):
        (status, body), _ = self.send("shop")
        self.wait_status(body["id"], "delivered")
        status, _ = http("POST", f"{self.base}/api/dead-letters/{body['id']}/replay",
                         body={}, headers={"X-Api-Key": ADMIN,
                                           "Content-Type": "application/json"})
        self.assertEqual(status, 409)


class ConfigTests(unittest.TestCase):
    def test_env_routes_json(self):
        cfg = config_from_env({
            "ROUTES_JSON": json.dumps({"stripe": {
                "secret": "whsec_x", "downstream_url": "https://example.com/hook",
                "allowed_event_types": ["payment.succeeded"]}}),
            "PORT": "9090", "ADMIN_API_KEY": "k",
        })
        self.assertEqual(cfg.port, 9090)
        self.assertEqual(cfg.routes["stripe"].allowed_event_types,
                         ("payment.succeeded",))
        self.assertFalse(cfg.using_dev_defaults)

    def test_dev_defaults_flagged(self):
        cfg = config_from_env({})
        self.assertTrue(cfg.using_dev_defaults)
        self.assertIn("demo", cfg.routes)

    def test_invalid_route_rejected(self):
        with self.assertRaises(ValueError):
            config_from_env({"ROUTES_JSON": json.dumps(
                {"x": {"secret": "", "downstream_url": "https://e.com"}})})


if __name__ == "__main__":
    unittest.main()
