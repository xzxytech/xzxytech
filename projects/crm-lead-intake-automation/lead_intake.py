"""CRM lead intake automation — self-built demo, synthetic data only.

Pipeline: validate -> normalize -> dedupe -> deterministic score/tier ->
mock GoHighLevel-shaped CRM payload -> dry-run alert -> failure log.

No network calls, no real CRM account, standard library only.
The same RULES constants are embedded in workflows/crm-lead-intake.n8n.json;
tests/test_lead_intake.py parses that file and asserts parity.
"""
from __future__ import annotations

import hashlib
import re
from copy import deepcopy

# --- Shared rules (mirrored verbatim in the n8n Code nodes) -----------------
RULES = {
    "HOT_THRESHOLD": 70,
    "WARM_THRESHOLD": 40,
    "WEIGHTS": {
        "phone": 15,
        "business_email": 15,
        "free_email": 5,
        "company": 10,
        "budget_high": 20,   # >= 5000
        "budget_mid": 12,    # >= 1000
        "budget_low": 5,     # > 0
        "timeline_urgent": 15,
        "timeline_month": 10,
        "message_long": 10,  # >= 80 chars
        "message_short": 5,  # >= 30 chars
        "source_referral": 10,
        "source_paid_ads": 8,
        "source_website": 5,
        "source_other": 2,
        "consent": 5,
    },
    "BUDGET_HIGH_MIN": 5000,
    "BUDGET_MID_MIN": 1000,
}
HOT_THRESHOLD = RULES["HOT_THRESHOLD"]
WARM_THRESHOLD = RULES["WARM_THRESHOLD"]

FREE_EMAIL_DOMAINS = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com"}
DISPOSABLE_DOMAINS = {"mailinator.com", "tempmail.example", "10minutemail.example"}
PAID_SOURCES = {"google_ads", "facebook_ads", "meta_ads", "tiktok_ads"}
URGENT_WORDS = ("urgent", "asap", "immediate", "this week", "this_week", "now")
MONTH_WORDS = ("this month", "this_month", "30 days", "next month")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def email_dedupe_key(email: str) -> str:
    """Lowercase and strip +tag so jane+ads@x.com matches jane@x.com."""
    e = normalize_email(email)
    if "@" not in e:
        return e
    local, domain = e.split("@", 1)
    local = local.split("+", 1)[0]
    if domain in ("gmail.com", "googlemail.com"):
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def phone_dedupe_key(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 10 else digits


def mask_email(email: str) -> str:
    e = normalize_email(email)
    if "@" not in e:
        return "***"
    local, domain = e.split("@", 1)
    return f"{local[:1]}***@{domain}"


def parse_budget(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    digits = re.sub(r"[^0-9.]", "", str(value or ""))
    try:
        return float(digits) if digits else 0.0
    except ValueError:
        return 0.0


def normalize_lead(raw: dict) -> dict:
    name = str(raw.get("name") or raw.get("full_name") or "").strip()
    parts = name.split(None, 1)
    return {
        "first_name": parts[0] if parts else "",
        "last_name": parts[1] if len(parts) > 1 else "",
        "name": name,
        "email": normalize_email(raw.get("email") or raw.get("work_email") or ""),
        "phone": str(raw.get("phone") or raw.get("phone_number") or "").strip(),
        "company": str(raw.get("company") or raw.get("company_name") or "").strip(),
        "budget_usd": parse_budget(raw.get("budget_usd", raw.get("budget"))),
        "timeline": str(raw.get("timeline") or raw.get("urgency") or "").strip().lower(),
        "message": str(raw.get("message") or raw.get("notes") or "").strip(),
        "source": str(raw.get("source") or raw.get("utm_source") or "website_form").strip().lower(),
        "consent": raw.get("consent") is True,
        "honeypot": str(raw.get("website") or "").strip(),  # hidden form field; humans leave empty
    }


def validate_lead(lead: dict) -> list[str]:
    errors = []
    if lead["honeypot"]:
        errors.append("honeypot_filled_spam")
    if not lead["name"]:
        errors.append("missing_name")
    if not EMAIL_RE.match(lead["email"]):
        errors.append("invalid_email")
    elif lead["email"].split("@", 1)[1] in DISPOSABLE_DOMAINS:
        errors.append("disposable_email")
    if not lead["consent"]:
        errors.append("missing_consent")
    if lead["phone"] and len(phone_dedupe_key(lead["phone"])) < 7:
        errors.append("invalid_phone")
    return errors


def score_lead(lead: dict) -> tuple[int, str, list[str]]:
    w = RULES["WEIGHTS"]
    score, reasons = 0, []

    def add(points: int, reason: str) -> None:
        nonlocal score
        score += points
        reasons.append(f"{reason}:+{points}")

    if len(phone_dedupe_key(lead["phone"])) >= 10:
        add(w["phone"], "reachable_phone")
    domain = lead["email"].split("@", 1)[1] if "@" in lead["email"] else ""
    if domain and domain not in FREE_EMAIL_DOMAINS:
        add(w["business_email"], "business_email")
    elif domain:
        add(w["free_email"], "free_email")
    if lead["company"]:
        add(w["company"], "company_named")
    if lead["budget_usd"] >= RULES["BUDGET_HIGH_MIN"]:
        add(w["budget_high"], "budget_high")
    elif lead["budget_usd"] >= RULES["BUDGET_MID_MIN"]:
        add(w["budget_mid"], "budget_mid")
    elif lead["budget_usd"] > 0:
        add(w["budget_low"], "budget_stated")
    if any(word in lead["timeline"] for word in URGENT_WORDS):
        add(w["timeline_urgent"], "timeline_urgent")
    elif any(word in lead["timeline"] for word in MONTH_WORDS):
        add(w["timeline_month"], "timeline_this_month")
    if len(lead["message"]) >= 80:
        add(w["message_long"], "detailed_message")
    elif len(lead["message"]) >= 30:
        add(w["message_short"], "message_present")
    if lead["source"] == "referral":
        add(w["source_referral"], "source_referral")
    elif lead["source"] in PAID_SOURCES:
        add(w["source_paid_ads"], "source_paid_ads")
    elif lead["source"] in ("website_form", "website", "form"):
        add(w["source_website"], "source_website")
    else:
        add(w["source_other"], "source_other")
    if lead["consent"]:
        add(w["consent"], "consent_given")
    score = min(score, 100)
    tier = "hot" if score >= HOT_THRESHOLD else "warm" if score >= WARM_THRESHOLD else "cold"
    return score, tier, reasons


STAGE_BY_TIER = {"hot": "mock_stage_hot_new", "warm": "mock_stage_warm_new", "cold": "mock_stage_cold_nurture"}


def build_crm_payload(lead: dict, score: int, tier: str, reasons: list[str]) -> dict:
    """GoHighLevel-shaped contact + opportunity. Mock IDs only; never sent."""
    contact_id = "mock_contact_" + hashlib.sha1(email_dedupe_key(lead["email"]).encode()).hexdigest()[:10]
    return {
        "contact": {
            "id": contact_id,
            "firstName": lead["first_name"],
            "lastName": lead["last_name"],
            "email": lead["email"],
            "phone": lead["phone"],
            "companyName": lead["company"],
            "source": lead["source"],
            "tags": [f"lead-tier-{tier}", f"source-{lead['source']}"],
            "customFields": {
                "lead_score": score,
                "lead_tier": tier,
                "lead_score_reasons": "; ".join(reasons),
                "budget_usd": lead["budget_usd"],
                "timeline": lead["timeline"],
            },
        },
        "opportunity": {
            "contactId": contact_id,
            "pipelineId": "mock_pipeline_sales",
            "pipelineStageId": STAGE_BY_TIER[tier],
            "name": f"{lead['company'] or lead['name']} - new lead ({tier})",
            "monetaryValue": lead["budget_usd"],
            "status": "open",
        },
    }


def merge_into_existing(existing: dict, lead: dict, score: int, tier: str) -> dict:
    """Update a duplicate without blanking good data; keep history + best score."""
    merged = deepcopy(existing)
    contact = merged["contact"]
    for field, value in (("phone", lead["phone"]), ("companyName", lead["company"]),
                         ("firstName", lead["first_name"]), ("lastName", lead["last_name"])):
        if value and not contact.get(field):
            contact[field] = value
    cf = contact.setdefault("customFields", {})
    cf["lead_score"] = max(int(cf.get("lead_score") or 0), score)
    cf["lead_tier"] = "hot" if cf["lead_score"] >= HOT_THRESHOLD else "warm" if cf["lead_score"] >= WARM_THRESHOLD else "cold"
    if lead["budget_usd"]:
        cf["budget_usd"] = lead["budget_usd"]
        merged["opportunity"]["monetaryValue"] = lead["budget_usd"]
    merged["opportunity"]["pipelineStageId"] = STAGE_BY_TIER[cf["lead_tier"]]
    tags = contact.setdefault("tags", [])
    for tag in (f"lead-tier-{cf['lead_tier']}", f"source-{lead['source']}"):
        if tag not in tags:
            tags.append(tag)
    merged["touch_count"] = int(merged.get("touch_count", 1)) + 1
    merged.setdefault("source_history", []).append(lead["source"])
    return merged


def process_leads(raw_leads: list[dict], existing_crm: list[dict] | None = None) -> dict:
    """Run the full intake. existing_crm items use build_crm_payload shape."""
    crm = deepcopy(existing_crm or [])
    index: dict[str, int] = {}
    for i, record in enumerate(crm):
        c = record["contact"]
        index[f"email:{email_dedupe_key(c.get('email', ''))}"] = i
        pk = phone_dedupe_key(c.get("phone", ""))
        if len(pk) >= 10:
            index[f"phone:{pk}"] = i

    decisions, alerts, failures = [], [], []
    for raw in raw_leads:
        lead = normalize_lead(raw)
        errors = validate_lead(lead)
        if errors:
            failures.append({"email_masked": mask_email(lead["email"]), "source": lead["source"],
                             "errors": errors, "action": "rejected_logged_not_sent_to_crm"})
            decisions.append({"email_masked": mask_email(lead["email"]), "action": "rejected",
                              "score": None, "tier": None, "errors": errors})
            continue
        score, tier, reasons = score_lead(lead)
        pk = phone_dedupe_key(lead["phone"])
        hit = index.get(f"email:{email_dedupe_key(lead['email'])}")
        matched_on = "email" if hit is not None else None
        if hit is None and len(pk) >= 10 and f"phone:{pk}" in index:
            hit, matched_on = index[f"phone:{pk}"], "phone"
        if hit is not None:
            crm[hit] = merge_into_existing(crm[hit], lead, score, tier)
            action, record = f"updated_existing_duplicate_matched_on_{matched_on}", crm[hit]
        else:
            record = build_crm_payload(lead, score, tier, reasons)
            record["touch_count"] = 1
            record["source_history"] = [lead["source"]]
            crm.append(record)
            hit = len(crm) - 1
            index[f"email:{email_dedupe_key(lead['email'])}"] = hit
            if len(pk) >= 10:
                index[f"phone:{pk}"] = hit
            action = "created_new"
        final_tier = record["contact"]["customFields"]["lead_tier"]
        decisions.append({"email_masked": mask_email(lead["email"]), "action": action,
                          "score": score, "tier": tier, "reasons": reasons})
        if final_tier in ("hot", "warm"):
            alerts.append({
                "channel": "placeholder_instant_alert",
                "would_send": False,
                "dry_run_reason": "alert node disabled in demo; enable only with client credentials",
                "text": f"[{final_tier.upper()}] {lead['name']} ({lead['company'] or 'no company'}) "
                        f"score={record['contact']['customFields']['lead_score']} source={lead['source']} action={action}",
            })
    summary = {
        "received": len(raw_leads),
        "created_new": sum(1 for d in decisions if d["action"] == "created_new"),
        "updated_duplicates": sum(1 for d in decisions if d["action"].startswith("updated_existing")),
        "rejected_logged": len(failures),
        "crm_records_total": len(crm),
        "alerts_dry_run": len(alerts),
        "alerts_actually_sent": 0,
    }
    return {"summary": summary, "decisions": decisions, "crm_records": crm,
            "alerts": alerts, "failure_log": failures}
