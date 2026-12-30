import io
import unittest
import zipfile
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from b2b_lead_list.core import (
    completeness_score,
    deduplicate,
    extract_domain,
    grade_record,
    normalize_company_name,
    normalize_company_size,
    normalize_country,
    normalize_website,
    read_input_csv,
    run_pipeline,
    validate_domain,
    write_csv,
)
from b2b_lead_list.xlsx_writer import write_xlsx

HEADER = "Company Name,Website,Industry,Country,City,Employees,Contact Page,Source URL\n"


def pipeline(csv_text, **kwargs):
    kwargs.setdefault("verified_date", date(2026, 12, 30))
    return run_pipeline(io.StringIO(csv_text), **kwargs)


class TestNormalization(unittest.TestCase):
    def test_name_strips_legal_suffix_case_and_punctuation(self):
        self.assertEqual(normalize_company_name("Acme Widgets, Inc."), "acme widgets")
        self.assertEqual(normalize_company_name("ACME WIDGETS"), "acme widgets")
        self.assertEqual(normalize_company_name("Cedar & Stone LLC"), "cedar and stone")
        self.assertEqual(
            normalize_company_name("Cedar and Stone Construction"),
            "cedar and stone construction",
        )

    def test_name_strips_diacritics_and_stacked_suffixes(self):
        self.assertEqual(normalize_company_name("Maison Lumière SAS"), "maison lumiere")
        self.assertEqual(normalize_company_name("Globex Holdings Ltd"), "globex")

    def test_extract_domain_from_messy_websites(self):
        self.assertEqual(extract_domain("https://www.Example.com/about?x=1"), "example.com")
        self.assertEqual(extract_domain("example.com/contact"), "example.com")
        self.assertEqual(extract_domain("www.example.co.uk"), "example.co.uk")
        self.assertEqual(extract_domain(""), "")
        # Email pasted into website column: only the domain survives.
        self.assertEqual(extract_domain("jane.doe@example.com"), "example.com")

    def test_validate_domain(self):
        self.assertEqual(validate_domain("example.com"), [])
        self.assertIn("no TLD", validate_domain("localhost"))
        self.assertTrue(any("IP address" in p for p in validate_domain("192.168.0.1")))
        self.assertTrue(any("platform" in p for p in validate_domain("linkedin.com")))
        self.assertTrue(any("underscore" in p for p in validate_domain("bad_domain.com")))

    def test_normalize_website(self):
        url, domain, problems = normalize_website("www.Example.com/pricing")
        self.assertEqual((url, domain, problems), ("https://example.com", "example.com", []))
        url, _, problems = normalize_website("htp://broken_domain")
        self.assertEqual(url, "")
        self.assertTrue(problems)

    def test_country_and_size_normalization(self):
        self.assertEqual(normalize_country("USA"), "United States (US)")
        self.assertEqual(normalize_country("uk"), "United Kingdom (GB)")
        self.assertEqual(normalize_company_size("120"), "51-200")
        self.assertEqual(normalize_company_size("11-50"), "11-50")
        self.assertEqual(normalize_company_size("10000+"), "10,001+")
        self.assertEqual(normalize_company_size("unknown"), "")


class TestDeduplication(unittest.TestCase):
    def test_domain_duplicate_merges_and_fills_gaps(self):
        result = pipeline(
            HEADER
            + "Acme Inc,acme.example,SaaS,USA,Boston,40,acme.example/contact,https://src.example/a\n"
            + "ACME,www.acme.example/about,SaaS,United States,,11-50,,https://src.example/b\n"
        )
        self.assertEqual(len(result.rows), 1)
        row = result.rows[0]
        self.assertEqual(row["merged_from_rows"], "1, 2")
        self.assertIn("https://src.example/a", row["source_url"])
        self.assertIn("https://src.example/b", row["source_url"])
        self.assertEqual(result.summary["duplicates_merged"], 1)

    def test_name_country_duplicate_without_website(self):
        result = pipeline(
            HEADER
            + "Cedar & Stone LLC,cedarstone.example,Construction,USA,Austin,25,,\n"
            + "Cedar and Stone,,Construction,USA,Austin,25,,\n"
        )
        # Different normalized names ("cedar and stone" both) + same country.
        self.assertEqual(len(result.rows), 1)

    def test_same_name_different_country_not_merged(self):
        result = pipeline(
            HEADER
            + "Delta Foods,deltafoods.example,Food,USA,Chicago,40,,\n"
            + "Delta Foods,deltafoods-ca.example,Food,Canada,Toronto,40,,\n"
        )
        self.assertEqual(len(result.rows), 2)

    def test_platform_domain_is_not_a_merge_key(self):
        result = pipeline(
            HEADER
            + "Alpha Consulting,linkedin.com/company/alpha,Consulting,USA,Boston,10,,\n"
            + "Beta Consulting,linkedin.com/company/beta,Consulting,USA,Boston,10,,\n"
        )
        self.assertEqual(len(result.rows), 2)

    def test_conflicting_values_are_logged_not_overwritten(self):
        result = pipeline(
            HEADER
            + "Sakura Robotics,sakura.example,Robotics,Japan,Osaka,480,sakura.example/contact,https://src.example/a\n"
            + "Sakura Robotics KK,sakura.example,Robotics,Japan,Osaka,900,,https://src.example/b\n"
        )
        self.assertEqual(len(result.rows), 1)
        self.assertIn("company_size", result.rows[0]["issues"])


class TestScoringAndGrades(unittest.TestCase):
    def test_completeness_weights_sum_to_100(self):
        full = {
            "company_name": "Acme", "website": "https://acme.example",
            "industry": "SaaS", "country": "United States (US)",
            "city": "Boston", "company_size": "11-50",
            "contact_page": "https://acme.example/contact",
            "source_url": "https://src.example/a",
        }
        self.assertEqual(completeness_score(full), 100)
        self.assertEqual(completeness_score({}), 0)

    def test_grade_a_b_c(self):
        result = pipeline(
            HEADER
            + "Acme,acme.example,SaaS,USA,Boston,40,acme.example/contact,https://src.example/a\n"
            + "Beta,beta.example,Retail,USA,Denver,,,https://src.example/b\n"
            + "Mystery Ventures,,,,,,,\n"
        )
        grades = {r["company_name"]: r["confidence_grade"] for r in result.rows}
        self.assertEqual(grades["Acme"], "A")
        self.assertEqual(grades["Beta"], "B")
        self.assertEqual(grades["Mystery Ventures"], "C")
        for row in result.rows:
            self.assertIn("completeness", row["grade_reasons"])
            self.assertEqual(row["verification_date"], "2026-12-30")

    def test_missing_fields_flagged(self):
        result = pipeline(HEADER + "Beta,beta.example,Retail,USA,,,, \n")
        self.assertIn("contact_page", result.rows[0]["missing_fields"])
        self.assertIn("source_url", result.rows[0]["missing_fields"])

    def test_live_check_failure_caps_grade_at_b(self):
        result = pipeline(
            HEADER
            + "Acme,acme.example,SaaS,USA,Boston,40,acme.example/contact,https://src.example/a\n",
            check_live=True,
            live_checker=lambda url: "unreachable (URLError)",
        )
        self.assertEqual(result.rows[0]["confidence_grade"], "B")
        self.assertIn("capped at B", result.rows[0]["grade_reasons"])


class TestComplianceAndRobustness(unittest.TestCase):
    def test_personal_columns_dropped(self):
        csv_text = (
            "Company Name,Website,Contact Email,First Name,Phone\n"
            "Acme,acme.example,jane.doe@acme.example,Jane,555-0100\n"
        )
        result = pipeline(csv_text)
        self.assertEqual(
            sorted(result.summary["dropped_personal_columns"]),
            ["Contact Email", "First Name", "Phone"],
        )
        self.assertNotIn("jane.doe", str(result.rows))

    def test_dirty_rows_do_not_crash(self):
        result = pipeline(
            HEADER
            + ",,,,,,,\n"
            + "Broken,htp://bad_domain,Wholesale,India,Mumbai,40,,\n"
            + "IP Co,192.168.1.1,IT,USA,Dallas,10,,\n"
            + "Placeholders,N/A,unknown,TBD,-,?,, \n"
        )
        self.assertEqual(result.summary["blank_rows_skipped"], 1)
        self.assertEqual(len(result.rows), 3)

    def test_empty_input_friendly_error(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            read_input_csv(io.StringIO(""))

    def test_unrecognized_headers_friendly_error(self):
        with self.assertRaisesRegex(ValueError, "none of the CSV headers"):
            read_input_csv(io.StringIO("foo,bar\n1,2\n"))

    def test_semicolon_delimiter_and_aliases(self):
        result = pipeline("Company;Domain;Sector;Country\nAcme;acme.example;SaaS;USA\n")
        self.assertEqual(result.rows[0]["domain"], "acme.example")
        self.assertEqual(result.rows[0]["industry"], "SaaS")


class TestOutputs(unittest.TestCase):
    def test_csv_output_roundtrip(self):
        result = pipeline(HEADER + "Acme,acme.example,SaaS,USA,Boston,40,,\n")
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.csv"
            write_csv(result.rows, dest)
            text = dest.read_text(encoding="utf-8")
        self.assertIn("confidence_grade", text.splitlines()[0])
        self.assertIn("Acme", text)

    def test_xlsx_is_valid_workbook_with_styles(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.xlsx"
            write_xlsx(dest, [
                ("Leads", ["company_name", "confidence_grade"],
                 [["Acme", "A"], ["Beta", "C"]]),
                ("Summary", ["metric", "value"], [["Input rows", "2"]]),
            ])
            with zipfile.ZipFile(dest) as archive:
                names = archive.namelist()
                sheet = archive.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn("xl/styles.xml", names)
        self.assertIn("Acme", sheet)
        self.assertIn('s="3"', sheet)  # grade A green style applied


if __name__ == "__main__":
    unittest.main()
