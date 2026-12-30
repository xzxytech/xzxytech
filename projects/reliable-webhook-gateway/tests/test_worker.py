"""Worker behaviour with an injected transport (no sockets)."""
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from reliable_webhook_gateway.config import Config, Route  # noqa: E402
from reliable_webhook_gateway.delivery import DeliveryOutcome, DeliveryWorker  # noqa: E402
from reliable_webhook_gateway.observability import get_logger  # noqa: E402
from reliable_webhook_gateway.security import payload_hash  # noqa: E402
from reliable_webhook_gateway.store import EventStore  # noqa: E402


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = EventStore(f"{self.tmp}/gw.db")
        self.config = Config(
            db_path=f"{self.tmp}/gw.db", max_attempts=3,
            base_delay_seconds=0.01, max_delay_seconds=0.05,
            circuit_failure_threshold=2, circuit_cooldown_seconds=60,
            routes={"shop": Route("shop", "s", "http://downstream.invalid/hook")},
        )
        self.logger = get_logger("test-worker", "CRITICAL")
        self.calls = 0

    def tearDown(self):
        self.store.close()

    def add_event(self, event_id):
        event = {"event_id": event_id, "event_type": "order.created",
                 "occurred_at": "2026-12-30T12:00:00Z", "data": {}}
        _, stored = self.store.claim(
            "shop", event, payload_hash(json.dumps(event).encode()))
        return stored

    def worker(self, transport):
        return DeliveryWorker(self.config, self.store, self.logger,
                              transport=transport)

    def test_network_error_is_retryable_then_dead_letters(self):
        self.config = Config(
            db_path=self.config.db_path, max_attempts=3,
            base_delay_seconds=0.01, max_delay_seconds=0.05,
            circuit_failure_threshold=100,  # isolate retry exhaustion
            routes=self.config.routes)
        stored = self.add_event("e-net")
        worker = self.worker(lambda r, e, a: DeliveryOutcome(None, "conn refused"))
        for _ in range(3):
            # Fast-forward the scheduled retry.
            self.store._conn.execute(
                "UPDATE events SET next_attempt_at=0 WHERE id=?", (stored.id,))
            self.store._conn.commit()
            self.assertTrue(worker.process_one())
        final = self.store.get(stored.id)
        self.assertEqual(final.status, "dead_letter")
        self.assertEqual(final.attempts, 3)

    def test_retry_after_header_wins_over_backoff(self):
        stored = self.add_event("e-429")
        worker = self.worker(lambda r, e, a: DeliveryOutcome(
            429, "rate limited", retry_after=0.04))
        worker.process_one()
        final = self.store.get(stored.id)
        self.assertEqual(final.status, "retry_scheduled")
        import time
        self.assertLessEqual(final.next_attempt_at - time.time(), 0.05)

    def test_circuit_breaker_parks_without_burning_attempts(self):
        first = self.add_event("e-a")
        second = self.add_event("e-b")
        third = self.add_event("e-c")
        worker = self.worker(lambda r, e, a: DeliveryOutcome(503, "down"))
        worker.process_one()  # e-a attempt 1, failure 1
        worker.process_one()  # e-b attempt 1, failure 2 -> circuit opens
        worker.process_one()  # e-c parked, no attempt burned
        parked = self.store.get(third.id)
        self.assertEqual(parked.attempts, 0)
        self.assertEqual(parked.status, "retry_scheduled")
        self.assertIn("circuit", parked.last_error)
        self.assertEqual(self.store.get(first.id).attempts, 1)
        self.assertEqual(self.store.get(second.id).attempts, 1)

    def test_missing_route_dead_letters(self):
        event = {"event_id": "e-orphan", "event_type": "x.y",
                 "occurred_at": "2026-12-30T12:00:00Z", "data": {}}
        _, stored = self.store.claim(
            "gone", event, payload_hash(json.dumps(event).encode()))
        worker = self.worker(lambda r, e, a: DeliveryOutcome(200))
        worker.process_one()
        self.assertEqual(self.store.get(stored.id).status, "dead_letter")


if __name__ == "__main__":
    unittest.main()
