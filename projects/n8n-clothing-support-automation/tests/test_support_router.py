"""Unit tests for the routing rules.

Run with either:
    python -m pytest -q
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from support_router import (  # noqa: E402
    Action,
    Intent,
    classify,
    extract_order_number,
    idempotency_key,
    load_knowledge_base,
    redact_pii,
    route_batch,
    route_message,
    summarise,
)

KB = load_knowledge_base(
    Path(__file__).resolve().parents[1] / "data" / "knowledge_base.json"
)


class ClassifyTests(unittest.TestCase):
    def test_sizing_question(self):
        intent, confidence, _ = classify("Does it run small?")
        self.assertIs(intent, Intent.SIZING)
        self.assertGreaterEqual(confidence, 0.7)

    def test_unknown_message(self):
        intent, confidence, phrases = classify("Do you have a store in Berlin?")
        self.assertIs(intent, Intent.UNKNOWN)
        self.assertEqual(confidence, 0.0)
        self.assertEqual(phrases, [])

    def test_chinese_sizing(self):
        intent, _, _ = classify("我的尺码应该选哪个？")
        self.assertIs(intent, Intent.SIZING)

    def test_ambiguous_message_scores_lower(self):
        _, clean, _ = classify("I want to exchange this")
        _, ambiguous, _ = classify("I want to exchange this, what size should I get?")
        self.assertLess(ambiguous, clean)


class RoutingTests(unittest.TestCase):
    def test_approved_answer_auto_replies(self):
        result = route_message("Does it run small?", KB)
        self.assertIs(result.action, Action.AUTO_REPLY)
        self.assertIn("true to size", result.reply)

    def test_complaint_always_escalates(self):
        result = route_message("It arrived damaged, I want a refund", KB)
        self.assertIs(result.action, Action.HUMAN_HANDOFF)
        self.assertIsNone(result.reply)

    def test_refund_escalates_even_with_stronger_sizing_match(self):
        # Regression test: sizing scores 1.00 and refund 0.90, but the
        # refund must win routing so it is never silently auto-answered.
        result = route_message("Does it run small? I want a refund.", KB)
        self.assertIs(result.intent, Intent.COMPLAINT)
        self.assertIs(result.action, Action.HUMAN_HANDOFF)
        self.assertIsNone(result.reply)

    def test_human_request_escalates(self):
        result = route_message("Please let me talk to a human", KB)
        self.assertIs(result.action, Action.HUMAN_HANDOFF)

    def test_order_status_without_number_escalates(self):
        result = route_message("Where is my order?", KB, order_lookup_verified=True)
        self.assertIs(result.action, Action.HUMAN_HANDOFF)
        self.assertIn("order number", result.reason)

    def test_order_status_without_verified_lookup_escalates(self):
        # Even with an order number, the bot must not invent a status.
        result = route_message("Where is my order 84127?", KB)
        self.assertIs(result.action, Action.HUMAN_HANDOFF)
        self.assertIn("not verified", result.reason)

    def test_order_status_with_verified_lookup_replies(self):
        result = route_message(
            "Where is my order 84127?", KB, order_lookup_verified=True
        )
        self.assertIs(result.action, Action.AUTO_REPLY)
        self.assertIn("84127", result.reply)

    def test_unknown_escalates(self):
        result = route_message("Do you sponsor football teams?", KB)
        self.assertIs(result.action, Action.HUMAN_HANDOFF)

    def test_missing_knowledge_entry_escalates(self):
        result = route_message("Does it run small?", {})
        self.assertIs(result.action, Action.HUMAN_HANDOFF)


class SafetyTests(unittest.TestCase):
    def test_pii_is_redacted_in_audit_log(self):
        result = route_message(
            "Does it run small? Email me at jane.doe@example.com or +44 7700 900123",
            KB,
        )
        logged = result.audit["message_redacted"]
        self.assertNotIn("jane.doe@example.com", logged)
        self.assertNotIn("7700", logged)

    def test_redact_pii_directly(self):
        self.assertEqual(redact_pii("a@b.com"), "[email]")

    def test_idempotency_key_is_stable_and_scoped(self):
        first = idempotency_key("instagram", "c-1", "m-1")
        again = idempotency_key("instagram", "c-1", "m-1")
        other = idempotency_key("instagram", "c-1", "m-2")
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)

    def test_extract_order_number(self):
        self.assertEqual(extract_order_number("order #84127 please"), "84127")
        self.assertIsNone(extract_order_number("no number here"))


class BatchTests(unittest.TestCase):
    def test_sample_batch_summary(self):
        import json

        samples = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "data"
                / "sample_messages.json"
            ).read_text(encoding="utf-8")
        )
        results = route_batch(samples, KB)
        summary = summarise(results)
        self.assertEqual(summary["total"], len(samples))
        self.assertEqual(
            summary["auto_reply"] + summary["human_handoff"], len(samples)
        )
        # The demo is deliberately conservative: complaints, human requests,
        # unverifiable orders and unknowns must all reach a person.
        self.assertGreaterEqual(summary["human_handoff"], 4)
        self.assertGreaterEqual(summary["auto_reply"], 4)


if __name__ == "__main__":
    unittest.main()
