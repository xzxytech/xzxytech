"""Check that the n8n classify node routes like the Python reference.

The workflow intentionally withholds order-status answers until a real
order-API lookup is wired in, so these cases use the Python router with
``order_lookup_verified=False`` -- the same state the demo workflow is in.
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

from support_router import load_knowledge_base, route_message  # noqa: E402

KB = load_knowledge_base(ROOT / "data" / "knowledge_base.json")

CASES = [
    "Hi, does it run small? I'm between M and L.",
    "Where is my order 84127? The tracking has not moved.",
    "Where is my order? It should have arrived by now.",
    "The hoodie arrived damaged and I want a refund right now.",
    "Does it run small? I want a refund.",
    "Can I exchange this for a different colour, and how do I send it back?",
    "How long does delivery take and what is the shipping cost?",
    "I want to talk to a human please, not a bot.",
    "What material is the overshirt made of?",
    "Do you have a store in Berlin?",
    "I want to exchange this, what size should I get?",
    "我的尺码应该选哪个？平时穿 L。",
]

NODE_HARNESS = r"""
const fs = require('fs');
const workflow = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const node = workflow.nodes.find(
  (n) => n.name === 'Classify Intent + Apply Guardrails'
);
const run = new Function('$input', node.parameters.jsCode);
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const results = cases.map((text, index) => {
  const input = {
    first: () => ({
      json: {
        channel: 'demo',
        conversation_id: 'demo-conversation',
        message_id: `m-${index}`,
        text,
      },
    }),
  };
  const out = run(input)[0].json;
  return {
    intent: out.intent,
    confidence: out.confidence,
    action: out.action,
    reason: out.reason,
    reply: out.reply,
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

        for text, workflow in zip(CASES, workflow_results):
            with self.subTest(text=text):
                reference = route_message(text, KB, order_lookup_verified=False)
                self.assertEqual(workflow["intent"], reference.intent.value)
                self.assertAlmostEqual(
                    workflow["confidence"], reference.confidence, places=3
                )
                self.assertEqual(workflow["action"], reference.action.value)
                self.assertEqual(workflow["reason"], reference.reason)
                self.assertEqual(workflow["reply"], reference.reply)


if __name__ == "__main__":
    unittest.main()
