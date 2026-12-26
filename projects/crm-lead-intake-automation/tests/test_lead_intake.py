import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lead_intake import (  # noqa: E402
    RULES, build_crm_payload, email_dedupe_key, normalize_lead,
    phone_dedupe_key, process_leads, score_lead, validate_lead,
)

HOT = {"name": "James Carter", "email": "james@carterroofing.example",
       "phone": "+1 214 555 0198", "company": "Carter Roofing Co", "budget_usd": 6000,
       "timeline": "urgent - this week", "source": "google_ads", "consent": True,
       "message": "Ad leads sit in an inbox for hours; we need instant routing to the rep on duty."}


class TestValidationAndNormalize(unittest.TestCase):
    def test_invalid_email_rejected(self):
        lead = normalize_lead({**HOT, "email": "not-an-email"})
        self.assertIn("invalid_email", validate_lead(lead))

    def test_honeypot_and_missing_consent_rejected(self):
        lead = normalize_lead({**HOT, "consent": False, "website": "http://spam.example"})
        errors = validate_lead(lead)
        self.assertIn("honeypot_filled_spam", errors)
        self.assertIn("missing_consent", errors)

    def test_disposable_email_rejected(self):
        lead = normalize_lead({**HOT, "email": "x@mailinator.com"})
        self.assertIn("disposable_email", validate_lead(lead))

    def test_email_dedupe_key_strips_tag_case_and_gmail_dots(self):
        self.assertEqual(email_dedupe_key("MARIA+ads@Bright.example"), "maria@bright.example")
        self.assertEqual(email_dedupe_key("ja.ne+ads@gmail.com"), "jane@gmail.com")

    def test_phone_dedupe_key_last_10_digits(self):
        self.assertEqual(phone_dedupe_key("+1 (214) 555-0198"), phone_dedupe_key("214-555-0198"))


class TestScoring(unittest.TestCase):
    def test_hot_lead_scores_at_or_above_threshold_with_reasons(self):
        score, tier, reasons = score_lead(normalize_lead(HOT))
        self.assertGreaterEqual(score, RULES["HOT_THRESHOLD"])
        self.assertEqual(tier, "hot")
        self.assertTrue(any(r.startswith("budget_high") for r in reasons))

    def test_cold_lead_below_warm_threshold(self):
        cold = {"name": "Tom", "email": "tom@yahoo.com", "message": "Price?",
                "source": "facebook_ads", "consent": True}
        score, tier, _ = score_lead(normalize_lead(cold))
        self.assertLess(score, RULES["WARM_THRESHOLD"])
        self.assertEqual(tier, "cold")

    def test_warm_band(self):
        warm = {"name": "Priya Nair", "email": "priya@gmail.com", "phone": "+1 646 555 0117",
                "budget_usd": 1200, "timeline": "this month", "source": "website_form",
                "consent": True, "message": "Opening a second clinic and comparing CRM options."}
        score, tier, _ = score_lead(normalize_lead(warm))
        self.assertEqual(tier, "warm")
        self.assertTrue(RULES["WARM_THRESHOLD"] <= score < RULES["HOT_THRESHOLD"])


class TestPipeline(unittest.TestCase):
    def test_duplicate_email_updates_instead_of_creating(self):
        result = process_leads([HOT, {**HOT, "email": "JAMES+ads@carterroofing.example",
                                      "budget_usd": 8000}])
        self.assertEqual(result["summary"]["created_new"], 1)
        self.assertEqual(result["summary"]["updated_duplicates"], 1)
        self.assertEqual(result["summary"]["crm_records_total"], 1)
        self.assertEqual(result["crm_records"][0]["touch_count"], 2)
        self.assertEqual(result["crm_records"][0]["opportunity"]["monetaryValue"], 8000)

    def test_duplicate_phone_matches_different_email(self):
        other = {**HOT, "name": "Office", "email": "office@carterroofing.example"}
        result = process_leads([HOT, other])
        self.assertIn("matched_on_phone", result["decisions"][1]["action"])
        self.assertEqual(result["summary"]["crm_records_total"], 1)

    def test_merge_never_blanks_existing_fields(self):
        sparse = {**HOT, "phone": "", "company": "", "budget_usd": 0}
        result = process_leads([HOT, sparse])
        contact = result["crm_records"][0]["contact"]
        self.assertEqual(contact["phone"], HOT["phone"])
        self.assertEqual(contact["companyName"], HOT["company"])

    def test_rejected_lead_logged_masked_and_not_in_crm(self):
        result = process_leads([{**HOT, "email": "bad"}])
        self.assertEqual(result["summary"]["crm_records_total"], 0)
        self.assertEqual(len(result["failure_log"]), 1)
        self.assertNotIn("james", json.dumps(result["failure_log"]).lower())

    def test_alerts_are_dry_run_and_only_hot_or_warm(self):
        cold = {"name": "Tom", "email": "tom@yahoo.com", "message": "Price?",
                "source": "facebook_ads", "consent": True}
        result = process_leads([HOT, cold])
        self.assertEqual(result["summary"]["alerts_actually_sent"], 0)
        self.assertEqual(len(result["alerts"]), 1)  # hot only, cold gets no instant alert
        self.assertFalse(result["alerts"][0]["would_send"])

    def test_crm_payload_is_gohighlevel_shaped_mock(self):
        lead = normalize_lead(HOT)
        score, tier, reasons = score_lead(lead)
        payload = build_crm_payload(lead, score, tier, reasons)
        self.assertTrue(payload["contact"]["id"].startswith("mock_contact_"))
        self.assertEqual(payload["opportunity"]["pipelineId"], "mock_pipeline_sales")
        self.assertIn("lead-tier-hot", payload["contact"]["tags"])


class TestN8nParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wf = json.loads((ROOT / "workflows" / "crm-lead-intake.n8n.json").read_text())
        cls.nodes = {n["name"]: n for n in cls.wf["nodes"]}

    def test_workflow_inactive_and_send_nodes_disabled_placeholder(self):
        self.assertFalse(self.wf["active"])
        for name in ("HTTP - CRM Write DISABLED Placeholder",
                     "HTTP - Instant Alert DISABLED Placeholder"):
            node = self.nodes[name]
            self.assertTrue(node.get("disabled"), name)
            self.assertIn("example.invalid", node["parameters"]["url"])
            self.assertIn("PLACEHOLDER", node["parameters"]["url"])

    def test_pipeline_node_chain_present(self):
        for name in ("Webhook - Form or Ad Lead", "Code - Validate and Normalize",
                     "IF - Valid Lead", "Code - Dedupe Keys and Score",
                     "Code - Build CRM Payload", "Code - Failure Log", "Respond to Webhook"):
            self.assertIn(name, self.nodes)
        conns = self.wf["connections"]
        self.assertEqual(conns["IF - Valid Lead"]["main"][1][0]["node"], "Code - Failure Log")

    def test_rules_constants_match_python(self):
        found = []
        for node in self.wf["nodes"]:
            code = node.get("parameters", {}).get("jsCode", "")
            m = re.search(r"const RULES = (\{.*?\});", code, re.S)
            if m:
                found.append(json.loads(m.group(1)))
        self.assertGreaterEqual(len(found), 2)  # validate + score nodes
        for rules in found:
            self.assertEqual(rules, RULES)


if __name__ == "__main__":
    unittest.main()
