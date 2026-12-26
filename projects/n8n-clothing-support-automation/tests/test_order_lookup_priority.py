"""Tests for the mock Shopify lookup, ticket priority and fallbacks.

Run with either:
    python -m pytest -q
    python -m unittest discover -s tests -v
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from support_router import (  # noqa: E402
    SYSTEM_FAILURE_FALLBACK,
    Action,
    Intent,
    MockShopifyOrderStore,
    TicketPriority,
    compute_ticket_priority,
    extract_email,
    load_knowledge_base,
    route_message,
)

KB = load_knowledge_base(ROOT / "data" / "knowledge_base.json")
STORE = MockShopifyOrderStore.from_json(ROOT / "data" / "mock_orders.json")


class MockOrderLookupTests(unittest.TestCase):
    def test_verified_order_releases_status(self):
        result = route_message(
            "Where is my order 84127? My email is maya@example.com",
            KB, order_store=STORE,
        )
        self.assertIs(result.action, Action.AUTO_REPLY)
        self.assertTrue(result.order_verified)
        self.assertIn("shipped", result.reply)
        self.assertIsNone(result.priority)
        self.assertIsNone(result.fallback_reply)

    def test_email_match_is_case_insensitive(self):
        self.assertIsNotNone(STORE.lookup("84127", "MAYA@EXAMPLE.COM"))

    def test_wrong_email_refuses_without_leaking_status(self):
        result = route_message(
            "Where is my order 84127? My email is someone.else@example.com",
            KB, order_store=STORE,
        )
        self.assertIs(result.action, Action.HUMAN_HANDOFF)
        self.assertFalse(result.order_verified)
        self.assertIsNone(result.reply)
        # Neither the status nor its detail may leak anywhere customer-
        # or log-facing: not in the fallback, not in the audit record.
        self.assertNotIn("shipped", result.fallback_reply)
        self.assertNotIn("shipped", json.dumps(result.audit))
        self.assertNotIn("maya@example.com", json.dumps(result.audit))

    def test_unknown_order_gets_same_generic_refusal(self):
        wrong_email = route_message(
            "Where is my order 84127? email nope@example.com",
            KB, order_store=STORE,
        )
        unknown = route_message(
            "Where is my order 99999? email maya@example.com",
            KB, order_store=STORE,
        )
        # Identical wording: the bot must not confirm an order exists.
        self.assertEqual(wrong_email.reason, unknown.reason)
        self.assertIs(unknown.action, Action.HUMAN_HANDOFF)

    def test_missing_email_escalates_for_verification_details(self):
        result = route_message(
            "Where is my order 84127?", KB, order_store=STORE
        )
        self.assertIs(result.action, Action.HUMAN_HANDOFF)
        self.assertIn("verification details missing", result.reason)

    def test_lookup_requires_both_number_and_email(self):
        self.assertIsNone(STORE.lookup("84127", None))
        self.assertIsNone(STORE.lookup(None, "maya@example.com"))
        self.assertIsNone(STORE.lookup("84127", "leo@example.com"))

    def test_extract_email(self):
        self.assertEqual(
            extract_email("mail me at a.b@example.com please"),
            "a.b@example.com",
        )
        self.assertIsNone(extract_email("no address here"))


class TicketPriorityTests(unittest.TestCase):
    def test_vip_damaged_refund_is_urgent(self):
        result = route_message(
            "Order 55501 arrived damaged with a torn seam. I want a refund.",
            KB, order_store=STORE,
            customer_tier="vip", order_total_usd=240.0,
        )
        self.assertIs(result.priority, TicketPriority.URGENT)
        self.assertIn("urgent", result.fallback_reply)

    def test_chargeback_is_urgent(self):
        priority = compute_ticket_priority(
            "I will file a chargeback", Intent.COMPLAINT
        )
        self.assertIs(priority, TicketPriority.URGENT)

    def test_plain_refund_is_high(self):
        result = route_message("I want a refund please", KB)
        self.assertIs(result.priority, TicketPriority.HIGH)

    def test_high_value_handoff_is_high(self):
        priority = compute_ticket_priority(
            "talk to a human", Intent.HUMAN_REQUEST, order_total_usd=150.0
        )
        self.assertIs(priority, TicketPriority.HIGH)

    def test_unknown_is_normal_and_routine_info_is_low(self):
        self.assertIs(
            compute_ticket_priority("hello?", Intent.UNKNOWN),
            TicketPriority.NORMAL,
        )
        # A sizing question only reaches a human when no approved
        # answer exists -- that ticket can wait behind money issues.
        result = route_message("Does it run small?", {})
        self.assertIs(result.action, Action.HUMAN_HANDOFF)
        self.assertIs(result.priority, TicketPriority.LOW)


class FallbackTests(unittest.TestCase):
    def test_every_handoff_carries_customer_fallback(self):
        for text in ("I want a refund", "talk to a human",
                     "Do you have a store in Berlin?"):
            with self.subTest(text=text):
                result = route_message(text, KB)
                self.assertIs(result.action, Action.HUMAN_HANDOFF)
                self.assertTrue(result.fallback_reply)
                self.assertIsNotNone(result.priority)

    def test_system_failure_fallback_is_honest(self):
        self.assertIn("went wrong on our side", SYSTEM_FAILURE_FALLBACK)
        self.assertIn("teammate will reply", SYSTEM_FAILURE_FALLBACK)


class WorkflowShapeTests(unittest.TestCase):
    """The shipped workflows keep side effects disabled by default."""

    def _load(self, name):
        return json.loads((ROOT / "workflow" / name).read_text())

    def test_mock_lookup_branch_exists_and_sends_stay_disabled(self):
        wf = self._load("clothing-support.workflow.json")
        names = [n["name"] for n in wf["nodes"]]
        self.assertIn("Shopify Order Lookup (MOCK)", names)
        self.assertIn("Order lookup needed?", names)
        for node in wf["nodes"]:
            if node["type"] == "n8n-nodes-base.httpRequest":
                self.assertTrue(node.get("disabled"), node["name"])
                self.assertIn("example.invalid", node["parameters"]["url"])

    def test_error_handler_has_customer_fallback_branch(self):
        wf = self._load("error-handler.workflow.json")
        names = [n["name"] for n in wf["nodes"]]
        self.assertIn("Compose Customer Fallback", names)
        self.assertIn("Send Customer Fallback (channel API)", names)
        send = next(n for n in wf["nodes"]
                    if n["name"] == "Send Customer Fallback (channel API)")
        self.assertTrue(send.get("disabled"))
        compose = next(n for n in wf["nodes"]
                       if n["name"] == "Compose Customer Fallback")
        self.assertIn("something went wrong", compose["parameters"]["jsCode"])


class AssetTests(unittest.TestCase):
    def test_display_assets_exist_and_are_referenced(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in ("architecture.svg", "demo-run.svg"):
            path = ROOT / "assets" / name
            self.assertTrue(path.exists(), name)
            self.assertTrue(path.read_text().lstrip().startswith("<svg"))
            self.assertIn(f"assets/{name}", readme)


if __name__ == "__main__":
    unittest.main()
