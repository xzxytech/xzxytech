"""Tests for extraction, grading, dedupe, outputs and the CLI.

Run:  python3 -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fact_check_workbook.cli import main as cli_main
from fact_check_workbook.core import (
    Claim,
    claims_from_csv,
    claims_from_lines,
    dedupe_claims,
    detect_signals,
    extract_claims,
    grade_claim,
    prioritised,
    split_sentences,
    summarise,
)
from fact_check_workbook.report import build_sheets, claims_csv, markdown_report
from fact_check_workbook.xlsx_writer import write_xlsx

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def graded(text):
    return grade_claim(Claim(text=text))


class ExtractionTests(unittest.TestCase):
    def test_percentage_sentence_extracted_high(self):
        claims = extract_claims("Sales rose by 37% last quarter.")
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].risk, "High")
        self.assertIn("percentage / statistic", claims[0].types)

    def test_money_and_date_extracted(self):
        claims = extract_claims("The plan costs $49 per month since March 2024.")
        self.assertEqual(len(claims), 1)
        self.assertIn("money", claims[0].signals)
        self.assertIn("date", claims[0].signals)

    def test_absolute_wording_high(self):
        claim = graded("This is the best tool and it never fails.")
        self.assertEqual(claim.risk, "High")
        self.assertIn("absolute", claim.signals)

    def test_hash_one_is_absolute_and_ranking(self):
        claim = graded("It was ranked #1 by the magazine.")
        self.assertIn("ranking", claim.signals)
        self.assertIn("absolute", claim.signals)
        self.assertNotIn("number", claim.signals)  # no double counting

    def test_medical_financial_legal_terms_high(self):
        self.assertEqual(graded("It lowers blood pressure in patients.").risk, "High")
        self.assertEqual(graded("Investors saw revenue and profit grow.").risk, "High")
        self.assertEqual(graded("The product is fully compliant with GDPR.").risk, "High")

    def test_named_entity_only_is_medium(self):
        claim = graded("The team at Northwind Sleep Co. works in Portland.")
        self.assertEqual(claim.risk, "Medium")
        self.assertEqual(claim.signals, ["named_entity"])

    def test_vague_quantity_medium(self):
        claim = graded("Most customers feel significantly better.")
        self.assertEqual(claim.risk, "Medium")

    def test_general_assertion_low(self):
        claim = graded("The company treats its staff well.")
        self.assertEqual(claim.risk, "Low")
        self.assertEqual(claim.types, ["general assertion"])

    def test_opinion_and_instruction_skipped(self):
        text = ("This pillow feels wonderful and you will love it.\n"
                "Click the button to see the colours.\n")
        self.assertEqual(extract_claims(text), [])

    def test_heading_and_code_fence_ignored(self):
        text = "# Sales up 99% in 2025\n\n```\ndiscount 50% code 12345\n```\n"
        self.assertEqual(extract_claims(text), [])

    def test_wrapped_paragraph_stays_one_claim(self):
        text = ("Northwind Sleep Co. says the pillow cut snoring\n"
                "by 62% in a 2025 trial of 1,240 adults.\n")
        claims = extract_claims(text)
        self.assertEqual(len(claims), 1)
        self.assertIn("62%", claims[0].text)

    def test_decimal_and_abbreviation_not_sentence_breaks(self):
        parts = split_sentences("It grew 2.5 times, e.g. in the U.S. market. Sales rose.")
        self.assertEqual(len(parts), 2)
        self.assertIn("2.5", parts[0])

    def test_spelled_number_with_noun(self):
        self.assertIn("number", detect_signals("The pillow comes in three colours."))
        self.assertNotIn("number", detect_signals("One of the colours is blue."))

    def test_chinese_claim_extracted(self):
        claims = extract_claims("这款枕头在2025年卖出了50万只，用户满意度达到98%。")
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].risk, "High")
        self.assertIn("percent", claims[0].signals)
        self.assertIn("date", claims[0].signals)

    def test_attribution_flagged_with_source_advice(self):
        claim = graded("Studies show the effect is real.")
        self.assertIn("attribution", claim.signals)
        self.assertTrue(any("cited study" in s for s in claim.suggested_sources))

    def test_suggested_sources_match_type(self):
        claim = graded("Revenue reached $4.2 million in 2024.")
        joined = " ".join(claim.suggested_sources)
        self.assertIn("filing", joined)

    def test_empty_text_extracts_nothing(self):
        self.assertEqual(extract_claims(""), [])
        self.assertEqual(extract_claims("   \n\n  "), [])


class DedupeAndSummaryTests(unittest.TestCase):
    def test_exact_duplicate_removed_and_noted(self):
        claims = extract_claims(
            "The pillow costs $89 today.\n\nThe pillow costs $89 today.\n")
        kept, removed = dedupe_claims(claims)
        self.assertEqual((len(kept), removed), (1, 1))
        self.assertIn("also at line 3", kept[0].notes)
        self.assertEqual(kept[0].claim_id, "C001")

    def test_punctuation_case_duplicate_removed(self):
        claims = [graded("Sales rose 37%."), graded("sales rose 37%")]
        kept, removed = dedupe_claims(claims)
        self.assertEqual((len(kept), removed), (1, 1))

    def test_summary_counts(self):
        claims, removed = dedupe_claims(extract_claims(
            "Sales rose 37% in 2025. Most users feel better. "
            "The team at Acme Corp works in Berlin."))
        summary = summarise(claims, removed)
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["high"], 1)
        self.assertEqual(summary["medium"], 2)
        self.assertEqual(summary["without_verdict"], 3)

    def test_prioritised_highest_score_first(self):
        claims, _ = dedupe_claims(extract_claims(
            "Most users feel better. Revenue hit $9 million in 2024, up 40%."))
        ordered = prioritised(claims)
        self.assertEqual(ordered[0].risk, "High")
        self.assertGreater(ordered[0].risk_score, ordered[1].risk_score)


class CsvInputTests(unittest.TestCase):
    def test_csv_aliases_and_preserved_review_fields(self):
        text = ("statement,status,verdict,evidence_url\n"
                "\"Sales rose 37%.\",Checked,Supported,https://example.com/data\n")
        claims = claims_from_csv(text)
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].status, "Checked")
        self.assertEqual(claims[0].verdict, "Supported")
        self.assertEqual(claims[0].evidence_url, "https://example.com/data")

    def test_csv_without_header_first_column(self):
        claims = claims_from_csv("Sales rose 37%.\nThe team works in Berlin.\n")
        self.assertEqual(len(claims), 2)

    def test_empty_csv(self):
        self.assertEqual(claims_from_csv(""), [])
        self.assertEqual(claims_from_csv("claim,status\n"), [])

    def test_claims_from_lines_keeps_general_assertions(self):
        claims = claims_from_lines("The company treats staff well.\n\nSales rose 37%.\n")
        self.assertEqual(len(claims), 2)
        self.assertEqual(claims[0].risk, "Low")


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.claims, self.removed = dedupe_claims(extract_claims(
            "Revenue hit $9 million in 2024. Most users feel better."))

    def test_xlsx_is_valid_workbook_with_sheets_and_dropdowns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.xlsx"
            write_xlsx(path, build_sheets(
                self.claims, title="T", input_name="draft.md",
                generated_on="2026-12-30", duplicates_removed=self.removed))
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
                workbook = archive.read("xl/workbook.xml").decode()
                claims_xml = archive.read("xl/worksheets/sheet1.xml").decode()
            self.assertIn("xl/styles.xml", names)
            for sheet in ("Claims", "Summary", "Rules"):
                self.assertIn(sheet, workbook)
            self.assertIn("dataValidation", claims_xml)
            self.assertIn("Not checked", claims_xml)
            self.assertIn("Supported", claims_xml)
            self.assertIn("Revenue hit $9 million", claims_xml)
            ElementTree.fromstring(claims_xml)  # well-formed XML

    def test_markdown_report_has_queue_boundary_and_signoff(self):
        report = markdown_report(
            self.claims, title="T", input_name="draft.md",
            generated_on="2026-12-30", duplicates_removed=0)
        self.assertIn("does not verify truth", report)
        self.assertIn("Review queue", report)
        self.assertIn("Sign-off", report)
        self.assertIn("C001", report)

    def test_markdown_escapes_pipes(self):
        claims, _ = dedupe_claims([graded("The ratio is 3 | 4 in 2025.")])
        report = markdown_report(claims, title="T", input_name="x",
                                 generated_on="2026-12-30")
        self.assertIn("3 \\| 4", report)

    def test_claims_csv_round_trip_shape(self):
        text = claims_csv(self.claims)
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 3)  # header + 2 claims
        self.assertIn("Evidence URL", lines[0])


class CliTests(unittest.TestCase):
    def test_cli_end_to_end_on_synthetic_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "wb.xlsx"
            md = Path(tmp) / "report.md"
            code = cli_main([str(EXAMPLES / "synthetic_ai_draft.md"),
                             "--xlsx", str(xlsx), "--md", str(md)])
            self.assertEqual(code, 0)
            self.assertTrue(xlsx.is_file() and xlsx.stat().st_size > 1000)
            report = md.read_text(encoding="utf-8")
            self.assertIn("Claims: **14**", report)
            self.assertIn("High 11", report)
            self.assertIn("Medium 3", report)

    def test_cli_empty_input_still_writes_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.md"
            empty.write_text("", encoding="utf-8")
            code = cli_main([str(empty), "--xlsx", str(Path(tmp) / "o.xlsx"),
                             "--md", str(Path(tmp) / "o.md")])
            self.assertEqual(code, 0)
            self.assertIn("No checkable claims", (Path(tmp) / "o.md").read_text())

    def test_cli_missing_file_returns_error_code(self):
        self.assertEqual(cli_main(["/nonexistent/draft.md"]), 2)

    def test_cli_csv_mode_preserves_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "r.md"
            code = cli_main([str(EXAMPLES / "synthetic_claims.csv"),
                             "--xlsx", str(Path(tmp) / "o.xlsx"), "--md", str(md)])
            self.assertEqual(code, 0)
            self.assertIn("Supported", md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
