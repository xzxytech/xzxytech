import csv
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from content_pipeline import (  # noqa: E402
    Draft, OptionalLLMRewriter, Source, build_schedule, extract_atoms,
    generate_drafts, load_queue, load_sources, merge_queue, quality_check,
    review, run_demo, save_queue, validate_source,
)

BASE = Path(__file__).resolve().parent.parent
GOOD = Source(
    id="t-1", title="Check the reply rate first",
    body=("Replies tell you more than opens because a reply costs effort. "
          "In this sample 7 of 10 emails asked for nothing at all. "
          "Ask for one action and measure the reply rate after 14 days. "
          "Before rewriting, compare against your own baseline twice."),
    audience="founders")


class TestPipeline(unittest.TestCase):
    def test_atom_extraction_prefers_numbers_and_keeps_order(self):
        atoms = extract_atoms(GOOD)
        self.assertTrue(any("7 of 10" in a for a in atoms))
        self.assertLessEqual(len(atoms), 4)

    def test_too_short_source_is_flagged_not_drafted(self):
        short = Source(id="t-2", title="Hi", body="Too short.")
        self.assertIn("[ERROR_TOO_SHORT]", validate_source(short))
        drafts, errors = generate_drafts([short], "2027-01-04")
        self.assertEqual(drafts, [])
        self.assertTrue(errors)

    def test_one_source_makes_three_platform_drafts(self):
        drafts, errors = generate_drafts([GOOD], "2027-01-04")
        self.assertEqual(errors, [])
        self.assertEqual({d.platform for d in drafts},
                         {"linkedin", "x_thread", "newsletter"})
        self.assertTrue(all(d.status == "pending" for d in drafts))

    def test_platforms_do_not_get_identical_text(self):
        drafts, _ = generate_drafts([GOOD], "2027-01-04")
        self.assertEqual(len({d.draft_text for d in drafts}), 3)

    def test_x_thread_posts_within_280_chars(self):
        long_src = Source(id="t-3", title="A very long title " * 8,
                          body=GOOD.body + " " + GOOD.body,
                          audience="founders")
        drafts, _ = generate_drafts([long_src], "2027-01-04")
        x = next(d for d in drafts if d.platform == "x_thread")
        for post in x.draft_text.split("\n\n"):
            self.assertLessEqual(len(post), 280)

    def test_newsletter_subject_under_50_chars(self):
        drafts, _ = generate_drafts([GOOD], "2027-01-04")
        nl = next(d for d in drafts if d.platform == "newsletter")
        subject = nl.draft_text.splitlines()[0].removeprefix("Subject: ")
        self.assertLess(len(subject), 50)

    def test_quality_gate_flags_cliches(self):
        notes = quality_check("linkedin",
                              "This game-changer will delve into growth.")
        self.assertEqual(len(notes), 2)

    def test_queue_csv_roundtrip_simulates_sheet(self):
        drafts, _ = generate_drafts([GOOD], "2027-01-04")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review_queue.csv"
            save_queue(drafts, path)
            with path.open(newline="", encoding="utf-8") as fh:
                header = next(csv.reader(fh))
            self.assertIn("status", header)
            loaded = load_queue(path)
        self.assertEqual([d.draft_id for d in loaded],
                         [d.draft_id for d in drafts])
        self.assertEqual(loaded[0].draft_text, drafts[0].draft_text)

    def test_review_transition_and_no_silent_overwrite(self):
        drafts, _ = generate_drafts([GOOD], "2027-01-04")
        review(drafts, "t-1-linkedin", "approved", "ok")
        with self.assertRaises(ValueError):
            review(drafts, "t-1-linkedin", "rejected")
        with self.assertRaises(KeyError):
            review(drafts, "nope", "approved")

    def test_merge_keeps_human_decisions_on_rerun(self):
        drafts, _ = generate_drafts([GOOD], "2027-01-04")
        review(drafts, "t-1-linkedin", "approved")
        fresh, _ = generate_drafts([GOOD], "2027-01-05")
        merged = merge_queue(drafts, fresh)
        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[0].status, "approved")

    def test_schedule_only_approved_and_never_publishes(self):
        drafts, _ = generate_drafts([GOOD], "2027-01-04")
        review(drafts, "t-1-linkedin", "approved")
        review(drafts, "t-1-newsletter", "rejected", "weak")
        records, counts = build_schedule(drafts, date(2027, 1, 5))
        self.assertEqual(counts, {"pending": 1, "approved": 1,
                                  "rejected": 1})
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["publish_mode"], "mock_disabled")
        self.assertFalse(records[0]["published"])

    def test_schedule_staggers_same_platform_across_days(self):
        drafts = [Draft(draft_id=f"d{i}", source_id="s", platform="linkedin",
                        title="T", draft_text="x", status="approved")
                  for i in range(3)]
        records, _ = build_schedule(drafts, date(2027, 1, 5))
        days = [r["scheduled_for"][:10] for r in records]
        self.assertEqual(days, ["2027-01-05", "2027-01-06", "2027-01-07"])

    def test_llm_slot_is_disabled_by_default(self):
        with self.assertRaises(RuntimeError):
            OptionalLLMRewriter().draft("linkedin", GOOD, ["a"])

    def test_demo_end_to_end_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_demo(BASE, Path(tmp))
            queue = load_queue(Path(tmp) / "review_queue.csv")
            schedule = json.loads(
                (Path(tmp) / "schedule_mock.json").read_text())
        self.assertEqual(summary["sources"], 3)
        self.assertEqual(summary["drafts"], 9)
        self.assertEqual(summary["status_counts"],
                         {"pending": 3, "approved": 5, "rejected": 1})
        self.assertEqual(summary["scheduled_mock"], 5)
        self.assertEqual(summary["published"], 0)
        self.assertEqual(len(queue), 9)
        self.assertTrue(all(not r["published"] for r in schedule))

    def test_synthetic_sources_load(self):
        sources = load_sources(BASE / "data" / "source_articles.json")
        self.assertEqual(len(sources), 3)
        self.assertTrue(all(not validate_source(s) for s in sources))


if __name__ == "__main__":
    unittest.main()
