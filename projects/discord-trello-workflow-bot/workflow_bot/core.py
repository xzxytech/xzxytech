"""Discord -> Trello workflow bot core (mock, stdlib only).

Synthetic Discord messages in, mock Trello board (local JSON-shaped dict) out.
No network, no tokens, no real accounts. Sending is disabled by design:
handle_message() only returns the reply text a real bot would post.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field, asdict
from datetime import date
from pathlib import Path

STATUSES = ("todo", "doing", "done")
# Only these roles may create or move cards. Everyone may read board/report.
WRITE_ROLES = frozenset({"manager", "admin"})

_MENTION = re.compile(r"@([\w.\-]+)")
_DUE = re.compile(r"\bdue:(\S+)")
_KEY = re.compile(r"\bkey:([\w.\-]+)")


@dataclass
class Card:
    id: str
    title: str
    assignee: str | None
    due: str | None
    status: str = "todo"
    created_by: str = ""
    idempotency_key: str = ""


@dataclass
class MockBoard:
    """Local stand-in for a Trello board: three lists, cards keyed by id."""

    cards: dict[str, Card] = field(default_factory=dict)
    _seq: int = 0
    _seen_keys: dict[str, str] = field(default_factory=dict)  # key -> card id

    def lists(self) -> dict[str, list[Card]]:
        return {s: [c for c in self.cards.values() if c.status == s] for s in STATUSES}

    def create_card(self, title, assignee, due, created_by, idempotency_key):
        """Return (card, created). A repeated key returns the original card."""
        if idempotency_key in self._seen_keys:
            return self.cards[self._seen_keys[idempotency_key]], False
        self._seq += 1
        card = Card(id=f"CARD-{self._seq:03d}", title=title, assignee=assignee,
                    due=due, created_by=created_by, idempotency_key=idempotency_key)
        self.cards[card.id] = card
        self._seen_keys[idempotency_key] = card.id
        return card, True

    def move_card(self, card_id: str, status: str) -> Card | None:
        card = self.cards.get(card_id.upper())
        if card is None or status not in STATUSES:
            return None
        card.status = status
        return card

    def to_json(self) -> str:
        return json.dumps(
            {"lists": {s: [asdict(c) for c in cs] for s, cs in self.lists().items()}},
            indent=2, ensure_ascii=False)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.to_json() + "\n", encoding="utf-8")


def _idempotency_key(msg: dict, title: str, assignee, due) -> str:
    explicit = _KEY.search(msg.get("content", ""))
    if explicit:
        return f"key:{explicit.group(1)}"
    if msg.get("message_id"):
        return f"msg:{msg['message_id']}"
    raw = f"{msg.get('channel','')}|{msg.get('author','')}|{title.lower()}|{assignee}|{due}"
    return "hash:" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def _can_write(msg: dict) -> bool:
    return bool(WRITE_ROLES & {r.lower() for r in msg.get("roles", [])})


def _deny(msg: dict, action: str) -> str:
    return (f"⛔ Permission denied: @{msg.get('author','?')} cannot {action}. "
            f"Required role: manager or admin. No change was made.")


def parse_task(content: str) -> tuple[str, str | None, str | None]:
    """'!task Fix login @alice due:2026-12-30' -> (title, assignee, due)."""
    body = content[len("!task"):].strip()
    assignee_m, due_m = _MENTION.search(body), _DUE.search(body)
    assignee = assignee_m.group(1) if assignee_m else None
    due = due_m.group(1) if due_m else None
    if due is not None:
        date.fromisoformat(due)  # raises ValueError on a bad date
    title = _KEY.sub("", _DUE.sub("", _MENTION.sub("", body)))
    return " ".join(title.split()), assignee, due


def daily_report(board: MockBoard, today: str) -> str:
    day = date.fromisoformat(today)
    by_status = Counter(c.status for c in board.cards.values())
    lines = [f"📋 Daily report — {today}",
             f"Total: {len(board.cards)} | todo: {by_status['todo']} | "
             f"doing: {by_status['doing']} | done: {by_status['done']}",
             "", "By assignee:"]
    people = sorted({c.assignee or "(unassigned)" for c in board.cards.values()})
    for person in people:
        mine = [c for c in board.cards.values() if (c.assignee or "(unassigned)") == person]
        cnt = Counter(c.status for c in mine)
        lines.append(f"- @{person}: todo {cnt['todo']}, doing {cnt['doing']}, done {cnt['done']}")
    overdue = [c for c in board.cards.values()
               if c.due and c.status != "done" and date.fromisoformat(c.due) < day]
    due_today = [c for c in board.cards.values()
                 if c.due == today and c.status != "done"]
    lines += ["", f"Overdue ({len(overdue)}):"]
    lines += [f"- {c.id} {c.title} (@{c.assignee}, due {c.due}, {c.status})" for c in overdue] or ["- none"]
    lines += [f"Due today ({len(due_today)}):"]
    lines += [f"- {c.id} {c.title} (@{c.assignee}, {c.status})" for c in due_today] or ["- none"]
    return "\n".join(lines)


HELP = ("Commands:\n"
        "!task <title> @assignee due:YYYY-MM-DD   create a card (manager/admin)\n"
        "!move <CARD-001> <todo|doing|done>      move a card (manager/admin)\n"
        "!board                                   show the board\n"
        "!report [YYYY-MM-DD]                     daily summary\n"
        "!help                                    this text")


def handle_message(board: MockBoard, msg: dict, today: str = "2026-12-27") -> str:
    """Process one synthetic Discord message; return the reply text (never sent)."""
    content = (msg.get("content") or "").strip()
    if not content.startswith("!"):
        return ""  # ordinary chat: bot stays silent
    cmd, _, rest = content.partition(" ")
    cmd = cmd.lower()

    if cmd == "!help":
        return HELP
    if cmd == "!board":
        out = []
        for status, cards in board.lists().items():
            out.append(f"[{status}] ({len(cards)})")
            out += [f"  {c.id} {c.title} (@{c.assignee or 'unassigned'}"
                    f"{', due ' + c.due if c.due else ''})" for c in cards]
        return "\n".join(out)
    if cmd == "!report":
        when = rest.strip() or today
        try:
            return daily_report(board, when)
        except ValueError:
            return f"⚠️ Invalid date '{when}'. Use YYYY-MM-DD, e.g. !report 2026-12-27"
    if cmd == "!task":
        if not _can_write(msg):
            return _deny(msg, "create cards")
        try:
            title, assignee, due = parse_task(content)
        except ValueError:
            return "⚠️ Invalid due date. Use due:YYYY-MM-DD, e.g. due:2026-12-30. No card created."
        if not title:
            return "⚠️ Missing title. Example: !task Fix login @alice due:2026-12-30"
        key = _idempotency_key(msg, title, assignee, due)
        card, created = board.create_card(title, assignee, due, msg.get("author", ""), key)
        if not created:
            return (f"↩️ Duplicate ignored: this command was already processed as "
                    f"{card.id} ({card.title}, {card.status}). No new card created.")
        return (f"✅ Created {card.id} in [todo]: {card.title} "
                f"→ @{card.assignee or 'unassigned'}"
                f"{', due ' + card.due if card.due else ''} (mock board, not real Trello)")
    if cmd == "!move":
        if not _can_write(msg):
            return _deny(msg, "move cards")
        parts = rest.split()
        if len(parts) != 2 or parts[1].lower() not in STATUSES:
            return "⚠️ Usage: !move <CARD-001> <todo|doing|done>"
        card = board.move_card(parts[0], parts[1].lower())
        if card is None:
            return f"⚠️ Card {parts[0].upper()} not found. Run !board to see card IDs."
        return f"🔀 Moved {card.id} ({card.title}) to [{card.status}]."
    return f"⚠️ Unknown command '{cmd}'. Type !help for the command list."
