"""Run the routing demo against the synthetic sample messages.

Usage:  python examples/run_demo.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from support_router import load_knowledge_base, route_batch, summarise  # noqa: E402


def main() -> None:
    kb = load_knowledge_base(ROOT / "data" / "knowledge_base.json")
    samples = json.loads((ROOT / "data" / "sample_messages.json").read_text())
    results = route_batch(samples, kb)

    for sample, result in zip(samples, results):
        marker = "AUTO " if result.action.value == "auto_reply" else "HUMAN"
        print(f"[{marker}] {result.intent.value:<17} "
              f"conf={result.confidence:.2f}  {sample['text']}")
        print(f"         -> {result.reason}")
    print()
    print(json.dumps(summarise(results), indent=2))


if __name__ == "__main__":
    main()
