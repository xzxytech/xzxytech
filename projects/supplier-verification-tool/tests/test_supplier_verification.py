"""Core-logic tests. Run: python -m unittest discover -s tests -v
(also collectable by pytest if installed)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from supplier_verification.cli import main as cli_main
from supplier_verification.core import (
    Supplier, assess_suppliers, band_for, names_match, normalize_name, recommendation)
from supplier_verification.loaders import load_input
from supplier_verification.report import render_html, render_markdown

ROOT = Path(__file__).resolve().parents[1]
META = {"product": "Widget", "required_certifications": ["CE"],
        "product_keywords": ["widget", "家居"]}


def good_supplier(**overrides):
    data = dict(
        company_name="Good Co", license_name="深圳市好家居有限公司",
        shop_name="深圳市好家居有限公司", payee_name="深圳市好家居有限公司",
        founded_year=2015, registered_capital_cny=5_000_000,
        business_scope="家居用品生产销售", registration_status="存续",
        entity_type="factory", claimed_type="factory", quote_cny=30.0,
        moq=100, sample_price_cny=40, lead_time_days=15,
        certifications=["CE"], contact_email="sales@good.example.com",
        payment_terms="30% deposit, balance before shipment")
    data.update(overrides)
    return Supplier(**data)


class TestThreeName(unittest.TestCase):
    def test_suffix_and_punctuation_normalisation(self):
        self.assertEqual(normalize_name("深圳市好家居有限公司"), "深圳市好家居")
        self.assertTrue(names_match("Good Home Co., Ltd.", "good home"))
        self.assertTrue(names_match("深圳市好家居有限公司", "深圳市好家居"))

    def test_mismatch_and_missing(self):
        self.assertFalse(names_match("深圳市好家居有限公司", "张伟"))
        self.assertIsNone(names_match("", "深圳市好家居有限公司"))
        self.assertIsNone(names_match(None, None))

    def test_payee_mismatch_is_red_flag_deduction(self):
        [a] = assess_suppliers([good_supplier(payee_name="张伟")], META, reference_year=2026)
        rules = {f.rule: f.deduction for f in a.findings}
        self.assertEqual(rules["three_name_payee_mismatch"], 25)
        self.assertTrue(any("beneficiary" in q for q in a.open_questions))


class TestScoring(unittest.TestCase):
    def test_clean_supplier_scores_green(self):
        [a] = assess_suppliers([good_supplier()], META, reference_year=2026)
        self.assertEqual((a.score, a.band), (100, "Green"))

    def test_new_thin_capital_supplier_deducted(self):
        [a] = assess_suppliers(
            [good_supplier(founded_year=2026, registered_capital_cny=50_000)],
            META, reference_year=2026)
        rules = {f.rule for f in a.findings}
        self.assertIn("age_under_1", rules)
        self.assertIn("capital_under_100k", rules)
        self.assertEqual(a.score, 65)

    def test_bait_quote_vs_median(self):
        suppliers = [good_supplier(company_name=n, quote_cny=q)
                     for n, q in [("A", 30), ("B", 32), ("C", 15)]]
        result = {a.supplier.company_name: a
                  for a in assess_suppliers(suppliers, META, reference_year=2026)}
        self.assertIn("quote_far_below_median",
                      {f.rule for f in result["C"].findings})
        self.assertLess(result["C"].score, result["A"].score)

    def test_bands_and_recommendation_never_red(self):
        self.assertEqual(band_for(75), "Green")
        self.assertEqual(band_for(74), "Yellow")
        self.assertEqual(band_for(49), "Red")
        bad = good_supplier(company_name="Bad", payee_name="张伟",
                            founded_year=2026, registered_capital_cny=10_000,
                            payment_terms="100% upfront")
        assessments = assess_suppliers([bad], META, reference_year=2026)
        self.assertEqual(assessments[0].band, "Red")
        self.assertIsNone(recommendation(assessments))

    def test_missing_certification_and_full_upfront(self):
        [a] = assess_suppliers(
            [good_supplier(certifications=[], payment_terms="100% upfront by T/T")],
            META, reference_year=2026)
        rules = {f.rule for f in a.findings}
        self.assertIn("certification_missing", rules)
        self.assertIn("payment_full_upfront", rules)


class TestInputAndOutput(unittest.TestCase):
    def test_synthetic_example_gradient(self):
        meta, suppliers = load_input(ROOT / "examples" / "suppliers.synthetic.json")
        self.assertTrue(meta["synthetic"])
        bands = [a.band for a in assess_suppliers(suppliers, meta, reference_year=2026)]
        self.assertEqual(bands, ["Green", "Green", "Yellow", "Red"])

    def test_csv_input(self):
        meta, suppliers = load_input(ROOT / "examples" / "suppliers.synthetic.csv")
        self.assertEqual(len(suppliers), 4)
        self.assertEqual(suppliers[0].certifications, ["OEKO-TEX", "ISO 9001"])

    def test_validation_errors_are_human_readable(self):
        with self.assertRaisesRegex(ValueError, "company_name.*required"):
            Supplier.from_dict({"quote_cny": 1})
        with self.assertRaisesRegex(ValueError, "unknown field"):
            Supplier.from_dict({"company_name": "X", "licence_name": "Y"})
        with self.assertRaisesRegex(ValueError, "not a number"):
            Supplier.from_dict({"company_name": "X", "quote_cny": "cheap!"})

    def test_report_separates_facts_and_states_boundary(self):
        meta, suppliers = load_input(ROOT / "examples" / "suppliers.synthetic.json")
        assessments = assess_suppliers(suppliers, meta, reference_year=2026)
        md = render_markdown(meta, assessments, generated="2026-12-30")
        for needle in ("SYNTHETIC EXAMPLE DATA", "not a factory audit",
                       "Confirmed facts", "Assumptions / supplier-claimed",
                       "Open questions", "Three-name consistency"):
            self.assertIn(needle, md)
        html = render_html(meta, assessments, generated="2026-12-30")
        self.assertIn("<table>", html)
        self.assertIn("Green", html)

    def test_cli_end_to_end_and_friendly_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = cli_main([str(ROOT / "examples" / "suppliers.synthetic.json"),
                             "--out-dir", tmp, "--reference-year", "2026"])
            self.assertEqual(code, 0)
            for name in ("verification.xlsx", "report.md", "report.html"):
                self.assertTrue((Path(tmp) / name).exists(), name)
        self.assertEqual(cli_main(["/nonexistent/input.json"]), 2)


if __name__ == "__main__":
    unittest.main()
