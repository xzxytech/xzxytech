"""Check that the n8n workflow routes like the Python reference.

The harness runs the classify node and then the mock Shopify lookup
node -- the same chain the workflow executes -- and compares the final
decision (intent, confidence, action, reason, reply, ticket priority,
customer fallback) against ``route_message`` with the mock order store.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from support_router import (  # noqa: E402
    MockShopifyOrderStore,
    load_knowledge_base,
    route_message,
)

KB = load_knowledge_base(ROOT / "data" / "knowledge_base.json")
STORE = MockShopifyOrderStore.from_json(ROOT / "data" / "mock_orders.json")

# Each case is a webhook payload minus the ids the harness adds.
CASES = [
    {"text": "Hi, does it run small? I'm between M and L."},
    {"text": "Where is my order 84127? My email is maya@example.com"},
    {"text": "Where is my order 84127? My email is someone.else@example.com"},
    {"text": "Where is my order 84127? The tracking has not moved."},
    {"text": "Order status for 90210 please, email leo@example.com"},
    {"text": "Where is my order? It should have arrived by now."},
    {"text": "The hoodie arrived damaged and I want a refund right now."},
    {"text": "Does it run small? I want a refund."},
    {"text": "Order 55501 arrived damaged with a torn seam. I want a refund.",
     "customer_tier": "vip", "order_total_usd": 240.0},
    {"text": "Can I exchange this for a different colour, and how do I send it back?"},
    {"text": "How long does delivery take and what is the shipping cost?"},
    {"text": "I want to talk to a human please, not a bot."},
    {"text": "What material is the overshirt made of?"},
    {"text": "Do you have a store in Berlin?"},
    {"text": "I want to exchange this, what size should I get?"},
    {"text": "我的尺码应该选哪个？平时穿 L。"},
]

NODE_HARNESS = r"""
const fs = require('fs');
const workflow = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const byName = (name) => workflow.nodes.find((n) => n.name === name);
const classify = new Function(
  '$input', byName('Classify Intent + Apply Guardrails').parameters.jsCode);
const lookup = new Function(
  '$input', byName('Shopify Order Lookup (MOCK)').parameters.jsCode);
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const wrap = (json) => ({ first: () => ({ json }) });
const results = cases.map((payload, index) => {
  const input = {
    channel: 'demo',
    conversation_id: 'demo-conversation',
    message_id: `m-${index}`,
    customer_tier: 'standard',
    order_total_usd: null,
    ...payload,
  };
  const classified = classify(wrap(input))[0].json;
  const out = lookup(wrap(classified))[0].json;
  return {
    intent: out.intent,
    confidence: out.confidence,
    action: out.action,
    reason: out.reason,
    reply: out.reply,
    priority: out.priority,
    fallback_reply: out.fallback_reply,
    order_verified: out.order_verified,
  };
});
process.stdout.write(JSON.stringify(results));
"""


@unittest.skipUnless(shutil.which("node"), "node is required for workflow parity")
class WorkflowParityTests(unittest.TestCase):
    def test_workflow_matches_python_reference(self):
        completed = subprocess.run(
            [
                "node",
                "-e",
                NODE_HARNESS,
                str(ROOT / "workflow" / "clothing-support.workflow.json"),
            ],
            input=json.dumps(CASES),
            text=True,
            capture_output=True,
            check=True,
        )
        workflow_results = json.loads(completed.stdout)
        self.assertEqual(len(workflow_results), len(CASES))

        for payload, workflow in zip(CASES, workflow_results):
            with self.subTest(text=payload["text"]):
                reference = route_message(
                    payload["text"],
                    KB,
                    order_store=STORE,
                    customer_tier=payload.get("customer_tier", "standard"),
                    order_total_usd=payload.get("order_total_usd"),
                )
                self.assertEqual(workflow["intent"], reference.intent.value)
                self.assertAlmostEqual(
                    workflow["confidence"], reference.confidence, places=3
                )
                self.assertEqual(workflow["action"], reference.action.value)
                self.assertEqual(workflow["reason"], reference.reason)
                self.assertEqual(workflow["reply"], reference.reply)
                self.assertEqual(
                    workflow["priority"],
                    reference.priority.value if reference.priority else None,
                )
                self.assertEqual(
                    workflow["fallback_reply"], reference.fallback_reply
                )
                self.assertEqual(
                    workflow["order_verified"], reference.order_verified
                )


if __name__ == "__main__":
    unittest.main()
