"""Run the synthetic demo: sample Discord messages -> mock Trello board.

Usage: python3 demo.py
Writes the final mock board to examples/board_snapshot.json.
Nothing is sent anywhere; replies are printed only.
"""
import json
from pathlib import Path

from workflow_bot import MockBoard, handle_message

ROOT = Path(__file__).parent


def main() -> None:
    messages = json.loads((ROOT / "examples" / "sample_messages.json").read_text(encoding="utf-8"))
    board = MockBoard()
    for msg in messages:
        reply = handle_message(board, msg, today="2026-12-27")
        print(f"[{msg['author']} / {','.join(msg['roles'])}] {msg['content']}")
        print(reply)
        print("-" * 60)
    out = ROOT / "examples" / "board_snapshot.json"
    board.save(out)
    print(f"Mock board snapshot written to {out.relative_to(ROOT)} "
          f"({len(board.cards)} cards). Sending is mock/disabled: no Discord or Trello account was touched.")


if __name__ == "__main__":
    main()
