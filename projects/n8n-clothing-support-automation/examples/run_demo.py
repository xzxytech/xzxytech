"""Run the routing demo against the synthetic sample messages.

Usage:  python examples/run_demo.py

All data is synthetic.  Order-status answers come from the mock Shopify
lookup in ``data/mock_orders.json`` and are released only when the order
number and the e-mail on the order both match.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from support_router import (  # noqa: E402
    MockShopifyOrderStore,
    load_knowledge_base,
    route_batch,
    summarise,
)


def main() -> None:
    kb = load_knowledge_base(ROOT / "data" / "knowledge_base.json")
    store = MockShopifyOrderStore.from_json(ROOT / "data" / "mock_orders.json")
    samples = json.loads((ROOT / "data" / "sample_messages.json").read_text())
    results = route_batch(samples, kb, order_store=store)

    for sample, result in zip(samples, results):
        marker = "AUTO " if result.action.value == "auto_reply" else "HUMAN"
        print(f"[{marker}] {result.intent.value:<17} "
              f"conf={result.confidence:.2f}  {sample['text']}")
        detail = result.reason
        if result.priority is not None:
            detail += f"  [ticket priority: {result.priority.value}]"
        print(f"         -> {detail}")
    print()
    print(json.dumps(summarise(results), indent=2))


if __name__ == "__main__":
    main()
