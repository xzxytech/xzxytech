import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workflow_bot import MockBoard, handle_message, parse_task

MGR = {"author": "lena", "roles": ["manager"], "channel": "ops"}
MEMBER = {"author": "ivy", "roles": ["member"], "channel": "ops"}


def msg(base, content, mid=None):
    m = dict(base, content=content)
    if mid:
        m["message_id"] = mid
    return m


class TestBot(unittest.TestCase):
    def setUp(self):
        self.board = MockBoard()

    def test_create_card_parses_title_assignee_due(self):
        reply = handle_message(self.board, msg(MGR, "!task Fix login @alice due:2026-12-30", "a1"))
        self.assertIn("CARD-001", reply)
        card = self.board.cards["CARD-001"]
        self.assertEqual((card.title, card.assignee, card.due, card.status),
                         ("Fix login", "alice", "2026-12-30", "todo"))

    def test_parse_task_without_assignee_or_due(self):
        self.assertEqual(parse_task("!task Water the plants"), ("Water the plants", None, None))

    def test_duplicate_message_id_does_not_create_second_card(self):
        handle_message(self.board, msg(MGR, "!task Fix login @alice due:2026-12-30", "dup"))
        reply = handle_message(self.board, msg(MGR, "!task Fix login @alice due:2026-12-30", "dup"))
        self.assertIn("Duplicate ignored", reply)
        self.assertEqual(len(self.board.cards), 1)

    def test_explicit_key_is_idempotent_even_with_new_message_id(self):
        handle_message(self.board, msg(MGR, "!task Ship boxes @bob key:ship-1", "x1"))
        reply = handle_message(self.board, msg(MGR, "!task Ship boxes @bob key:ship-1", "x2"))
        self.assertIn("Duplicate ignored", reply)
        self.assertEqual(len(self.board.cards), 1)

    def test_member_cannot_create_and_gets_clear_denial(self):
        reply = handle_message(self.board, msg(MEMBER, "!task Sneaky task @ivy", "p1"))
        self.assertIn("Permission denied", reply)
        self.assertIn("manager or admin", reply)
        self.assertEqual(len(self.board.cards), 0)

    def test_member_cannot_move(self):
        handle_message(self.board, msg(MGR, "!task Real task @alice", "p2"))
        reply = handle_message(self.board, msg(MEMBER, "!move CARD-001 done", "p3"))
        self.assertIn("Permission denied", reply)
        self.assertEqual(self.board.cards["CARD-001"].status, "todo")

    def test_move_through_statuses(self):
        handle_message(self.board, msg(MGR, "!task Real task @alice", "s1"))
        self.assertIn("[doing]", handle_message(self.board, msg(MGR, "!move CARD-001 doing", "s2")))
        self.assertIn("[done]", handle_message(self.board, msg(MGR, "!move card-001 done", "s3")))
        self.assertEqual([c.id for c in self.board.lists()["done"]], ["CARD-001"])

    def test_move_unknown_card_and_bad_status(self):
        self.assertIn("not found", handle_message(self.board, msg(MGR, "!move CARD-999 done", "u1")))
        self.assertIn("Usage", handle_message(self.board, msg(MGR, "!move CARD-001 banana", "u2")))

    def test_invalid_due_date_creates_nothing(self):
        reply = handle_message(self.board, msg(MGR, "!task Bad date @alice due:2026-13-40", "d1"))
        self.assertIn("Invalid due date", reply)
        self.assertEqual(len(self.board.cards), 0)

    def test_empty_title_rejected(self):
        reply = handle_message(self.board, msg(MGR, "!task @alice due:2026-12-30", "e1"))
        self.assertIn("Missing title", reply)
        self.assertEqual(len(self.board.cards), 0)

    def test_daily_report_counts_overdue_and_due_today(self):
        handle_message(self.board, msg(MGR, "!task Late one @alice due:2026-12-26", "r1"))
        handle_message(self.board, msg(MGR, "!task Today one @bob due:2026-12-27", "r2"))
        handle_message(self.board, msg(MGR, "!task Future one @alice due:2026-12-30", "r3"))
        handle_message(self.board, msg(MGR, "!move CARD-003 done", "r4"))
        report = handle_message(self.board, msg(MEMBER, "!report 2026-12-27", "r5"))
        self.assertIn("Total: 3 | todo: 2 | doing: 0 | done: 1", report)
        self.assertIn("@alice: todo 1, doing 0, done 1", report)
        self.assertIn("Overdue (1):", report)
        self.assertIn("Due today (1):", report)

    def test_board_help_unknown_and_plain_chat(self):
        handle_message(self.board, msg(MGR, "!task Visible @alice", "b1"))
        self.assertIn("[todo] (1)", handle_message(self.board, msg(MEMBER, "!board", "b2")))
        self.assertIn("!task", handle_message(self.board, msg(MEMBER, "!help", "b3")))
        self.assertIn("Unknown command", handle_message(self.board, msg(MGR, "!frobnicate", "b4")))
        self.assertEqual(handle_message(self.board, msg(MGR, "just chatting", "b5")), "")


if __name__ == "__main__":
    unittest.main()
