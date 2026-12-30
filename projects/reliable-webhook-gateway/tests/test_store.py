import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from reliable_webhook_gateway.security import payload_hash  # noqa: E402
from reliable_webhook_gateway.store import ClaimResult, EventStore  # noqa: E402


def make_event(event_id="e1", note="a"):
    return {"event_id": event_id, "event_type": "order.created",
            "occurred_at": "2026-12-30T12:00:00Z", "data": {"note": note}}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = f"{self.tmp}/test.db"
        self.store = EventStore(self.db)

    def tearDown(self):
        self.store.close()

    def claim(self, event, source="shop"):
        import json
        return self.store.claim(source, event, payload_hash(json.dumps(event).encode()))

    def test_claim_new_duplicate_conflict(self):
        result, stored = self.claim(make_event())
        self.assertEqual(result, ClaimResult.NEW)
        result2, stored2 = self.claim(make_event())
        self.assertEqual(result2, ClaimResult.DUPLICATE)
        self.assertEqual(stored.id, stored2.id)
        result3, _ = self.claim(make_event(note="changed"))
        self.assertEqual(result3, ClaimResult.CONFLICT)

    def test_same_event_id_different_source_is_independent(self):
        self.claim(make_event(), source="shop-a")
        result, _ = self.claim(make_event(), source="shop-b")
        self.assertEqual(result, ClaimResult.NEW)

    def test_dedup_survives_restart(self):
        self.claim(make_event())
        self.store.close()
        self.store = EventStore(self.db)
        result, _ = self.claim(make_event())
        self.assertEqual(result, ClaimResult.DUPLICATE)

    def test_delivering_events_recovered_on_restart(self):
        _, stored = self.claim(make_event())
        due = self.store.claim_due()
        self.assertEqual(due.id, stored.id)
        self.assertEqual(self.store.get(stored.id).status, "delivering")
        self.store.close()
        self.store = EventStore(self.db)  # simulated crash + restart
        recovered = self.store.get(stored.id)
        self.assertEqual(recovered.status, "retry_scheduled")
        self.assertIsNotNone(self.store.claim_due())

    def test_state_machine_and_replay(self):
        _, stored = self.claim(make_event())
        self.store.claim_due()
        self.store.record_attempt(stored.id, 1, "dead_letter", 503, "down", 12.0)
        self.store.mark_dead_letter(stored.id, 1, "down")
        self.assertEqual(self.store.get(stored.id).status, "dead_letter")
        replayed = self.store.replay(stored.id)
        self.assertEqual(replayed.status, "pending")
        self.assertEqual(replayed.attempts, 0)
        # Replay is only legal from dead_letter.
        self.assertIsNone(self.store.replay(stored.id))
        history = self.store.attempts_for(stored.id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["http_status"], 503)

    def test_counts_and_listing(self):
        self.claim(make_event("e1"))
        _, second = self.claim(make_event("e2"))
        self.store.mark_dead_letter(second.id, 4, "down")
        counts = self.store.counts_by_status()
        self.assertEqual(counts["pending"], 1)
        self.assertEqual(counts["dead_letter"], 1)
        self.assertEqual(len(self.store.list_events(status="dead_letter")), 1)
        self.assertEqual(len(self.store.list_events(source="shop")), 2)


if __name__ == "__main__":
    unittest.main()
