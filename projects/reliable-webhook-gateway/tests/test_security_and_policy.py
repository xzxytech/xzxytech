import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from reliable_webhook_gateway.delivery import (  # noqa: E402
    CircuitBreaker,
    backoff_delay,
    is_retryable,
    parse_retry_after,
)
from reliable_webhook_gateway.security import sign, validate_event, verify_signature  # noqa: E402


class SignatureTests(unittest.TestCase):
    def test_valid_signature(self):
        raw = b'{"event_id":"e1"}'
        header = sign("s3cret", 1000, raw)
        ok, _ = verify_signature("s3cret", "1000", raw, header, now=1100)
        self.assertTrue(ok)

    def test_wrong_secret_rejected(self):
        raw = b"{}"
        ok, reason = verify_signature("s3cret", "1000", raw,
                                      sign("other", 1000, raw), now=1000)
        self.assertFalse(ok)
        self.assertIn("mismatch", reason)

    def test_stale_timestamp_rejected(self):
        raw = b"{}"
        ok, reason = verify_signature("s3cret", "1000", raw,
                                      sign("s3cret", 1000, raw), now=2000)
        self.assertFalse(ok)
        self.assertIn("tolerance", reason)

    def test_missing_and_garbage_headers(self):
        self.assertFalse(verify_signature("s", None, b"{}", "x")[0])
        self.assertFalse(verify_signature("s", "abc", b"{}", "x")[0])
        self.assertFalse(verify_signature("s", "1000", b"{}", None)[0])

    def test_tampered_body_rejected(self):
        header = sign("s3cret", 1000, b'{"amount":1}')
        ok, _ = verify_signature("s3cret", "1000", b'{"amount":999}', header, now=1000)
        self.assertFalse(ok)


class ValidationTests(unittest.TestCase):
    def valid(self):
        return {"event_id": "e1", "event_type": "order.created",
                "occurred_at": "2026-12-30T12:00:00Z", "data": {"x": 1}}

    def test_valid_event(self):
        self.assertEqual(validate_event(self.valid()), [])

    def test_missing_fields(self):
        errors = validate_event({"event_id": "e1"})
        self.assertEqual(len(errors), 3)

    def test_bad_types(self):
        event = self.valid()
        event["data"] = [1, 2]
        event["occurred_at"] = "yesterday"
        errors = validate_event(event)
        self.assertEqual(len(errors), 2)

    def test_allowlist(self):
        errors = validate_event(self.valid(), ("payment.succeeded",))
        self.assertEqual(len(errors), 1)
        self.assertEqual(validate_event(self.valid(), ("order.created",)), [])

    def test_non_object(self):
        self.assertTrue(validate_event([1, 2]))


class RetryPolicyTests(unittest.TestCase):
    def test_retryable_statuses(self):
        for status in (408, 425, 429, 500, 502, 503):
            self.assertTrue(is_retryable(status), status)
        for status in (200, 400, 401, 403, 404, 422):
            self.assertFalse(is_retryable(status), status)

    def test_backoff_is_capped_full_jitter(self):
        rng = random.Random(7)
        for attempt in range(1, 10):
            delay = backoff_delay(attempt, base=1.0, cap=30.0, rng=rng)
            self.assertGreaterEqual(delay, 0)
            self.assertLessEqual(delay, min(2 ** (attempt - 1), 30.0))

    def test_retry_after_parsing(self):
        self.assertEqual(parse_retry_after("12", cap=60), 12.0)
        self.assertEqual(parse_retry_after("9999", cap=60), 60.0)
        self.assertIsNone(parse_retry_after(None, cap=60))
        self.assertIsNone(parse_retry_after("Wed, 21 Oct 2026 07:28:00 GMT", cap=60))
        self.assertIsNone(parse_retry_after("-5", cap=60))


class CircuitBreakerTests(unittest.TestCase):
    def test_opens_after_threshold_and_recovers(self):
        breaker = CircuitBreaker(threshold=3, cooldown_seconds=60)
        self.assertTrue(breaker.allow("down", now=1000))
        self.assertFalse(breaker.record_failure("down", now=1000))
        self.assertFalse(breaker.record_failure("down", now=1000))
        self.assertTrue(breaker.record_failure("down", now=1000))  # opens
        self.assertFalse(breaker.allow("down", now=1030))
        self.assertTrue(breaker.allow("down", now=1061))

    def test_success_resets_failures(self):
        breaker = CircuitBreaker(threshold=2, cooldown_seconds=60)
        breaker.record_failure("down", now=0)
        breaker.record_success("down")
        self.assertFalse(breaker.record_failure("down", now=0))
        self.assertTrue(breaker.allow("down", now=0))


if __name__ == "__main__":
    unittest.main()
