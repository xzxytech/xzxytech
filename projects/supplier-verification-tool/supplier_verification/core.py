"""Core data model and transparent, rule-based risk scoring.

Every deduction is a named rule with a human-readable reason, so a buyer can
see exactly why a supplier scored the way it did and what to ask next.
No black-box model, no hidden weights: see SCORING_RULES and README.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

# The classic desktop check for Chinese suppliers: does the name on the
# business licence match the 1688/Alibaba shop name and, most importantly,
# the bank beneficiary (payee) name? A payee that is a different company --
# or a private individual -- is a well-known payment-diversion red flag.
_SUFFIXES = [
    "有限责任公司", "股份有限公司", "有限公司", "集团有限公司", "集团",
    "co., ltd.", "co.,ltd", "company limited", "limited", "ltd.", "ltd",
    "inc.", "inc", "llc", "gmbh", "s.a.", "b.v.",
]
_PUNCT = re.compile(r"[\s\-_·•.,，。()（）\[\]【】'\"&/\\]+")


def normalize_name(name: Optional[str]) -> str:
    """Normalise a company/shop/payee name for comparison.

    Lower-cases, strips whitespace/punctuation and common legal suffixes.
    Deliberately no fuzzy matching: near-misses must surface for a human.
    """
    if not name:
        return ""
    text = str(name).strip().lower()
    for suffix in _SUFFIXES:
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
    return _PUNCT.sub("", text)


def names_match(a: Optional[str], b: Optional[str]) -> Optional[bool]:
    """True/False if both names present, None if either is missing."""
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return None
    return na == nb


@dataclass
class Supplier:
    company_name: str
    license_name: str = ""
    shop_name: str = ""
    payee_name: str = ""
    founded_year: Optional[int] = None
    registered_capital_cny: Optional[float] = None
    business_scope: str = ""
    registration_status: str = ""
    entity_type: str = ""
    claimed_type: str = ""
    quote_cny: Optional[float] = None
    moq: Optional[int] = None
    sample_price_cny: Optional[float] = None
    lead_time_days: Optional[int] = None
    certifications: list = field(default_factory=list)
    contact_email: str = ""
    contact_public: str = ""
    payment_terms: str = ""
    platform_years: Optional[float] = None
    platform_rating: Optional[float] = None
    sources: list = field(default_factory=list)
    verified_fields: list = field(default_factory=list)
    notes: str = ""

    @classmethod
    def from_dict(cls, raw: dict, index: int = 0) -> "Supplier":
        if not isinstance(raw, dict):
            raise ValueError(
                f"supplier #{index + 1}: expected an object, got {type(raw).__name__}")
        name = str(raw.get("company_name") or "").strip()
        if not name:
            raise ValueError(f"supplier #{index + 1}: 'company_name' is required")
        known = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
        unknown = sorted(set(raw) - known)
        if unknown:
            raise ValueError(
                f"supplier '{name}': unknown field(s) {', '.join(unknown)} "
                "-- check spelling against docs/input-schema.md")
        data = {k: v for k, v in raw.items() if k in known}
        data["company_name"] = name
        for list_field in ("certifications", "sources", "verified_fields"):
            value = data.get(list_field)
            if isinstance(value, str):
                data[list_field] = [p.strip() for p in re.split(r"[;；,，]", value) if p.strip()]
            elif value is None:
                data[list_field] = []
        try:
            for num_field in ("founded_year", "moq", "lead_time_days"):
                if data.get(num_field) in ("", None):
                    data[num_field] = None
                elif data.get(num_field) is not None:
                    data[num_field] = int(float(data[num_field]))
            for num_field in ("registered_capital_cny", "quote_cny", "sample_price_cny",
                              "platform_years", "platform_rating"):
                if data.get(num_field) in ("", None):
                    data[num_field] = None
                elif data.get(num_field) is not None:
                    data[num_field] = float(
                        str(data[num_field]).replace(",", "").replace("¥", "").strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"supplier '{name}': a numeric field is not a number ({exc})") from exc
        return cls(**data)


@dataclass
class Finding:
    rule: str
    deduction: int
    severity: str  # red | yellow | info | positive
    reason: str
    question: str = ""


@dataclass
class Assessment:
    supplier: Supplier
    score: int
    band: str  # Green | Yellow | Red
    findings: list = field(default_factory=list)
    three_name: dict = field(default_factory=dict)
    quote_deviation_pct: Optional[float] = None
    age_years: Optional[int] = None

    @property
    def open_questions(self) -> list:
        seen, out = set(), []
        for f in self.findings:
            if f.question and f.question not in seen:
                seen.add(f.question)
                out.append(f.question)
        return out

    @property
    def positives(self) -> list:
        return [f.reason for f in self.findings if f.severity == "positive"]


SCORING_RULES = [
    ("three_name_payee_mismatch", 25, "Payee (bank beneficiary) name != business-licence name"),
    ("three_name_shop_mismatch", 10, "Shop name != business-licence name (may be a brand shop; needs explanation)"),
    ("three_name_missing", 8, "Per missing name among licence / shop / payee (capped at 16)"),
    ("registration_inactive", 30, "Registration status is not active"),
    ("age_under_1", 20, "Company founded less than 1 year ago"),
    ("age_under_2", 12, "Company founded 1 to <2 years ago"),
    ("age_under_3", 6, "Company founded 2 to <3 years ago"),
    ("age_unknown", 8, "Founding year unknown"),
    ("capital_under_100k", 15, "Registered capital below CNY 100,000"),
    ("capital_under_500k", 8, "Registered capital CNY 100,000 to <500,000"),
    ("capital_unknown", 6, "Registered capital unknown"),
    ("scope_missing", 6, "Business scope not recorded"),
    ("scope_mismatch", 10, "Business scope contains none of the product keywords"),
    ("quote_far_below_median", 14, "Quote >35% below the median of compared quotes (possible bait pricing)"),
    ("quote_below_median", 6, "Quote 20-35% below the median of compared quotes"),
    ("quote_far_above_median", 8, "Quote >50% above the median (spec mismatch or uncompetitive)"),
    ("quote_above_median", 4, "Quote 30-50% above the median"),
    ("quote_missing", 6, "No unit quote recorded"),
    ("moq_missing", 5, "MOQ not recorded"),
    ("sample_price_missing", 4, "Sample price not recorded"),
    ("lead_time_missing", 5, "Lead time not recorded"),
    ("lead_time_unrealistic", 10, "Lead time <=3 days for a bulk order (unrealistic for production)"),
    ("lead_time_long", 8, "Lead time >60 days"),
    ("lead_time_longish", 4, "Lead time 46-60 days"),
    ("certification_missing", 12, "A required certification is missing / not evidenced"),
    ("certification_none", 10, "No certifications recorded at all"),
    ("contact_missing", 6, "No public contact recorded"),
    ("contact_personal_email", 5, "Only a personal-style email domain (qq/163/gmail...) is listed"),
    ("payment_full_upfront", 15, "100% payment upfront before production/shipment"),
    ("payment_personal_channel", 25, "Payment to a personal account / Western Union / crypto requested"),
    ("payment_half_upfront", 6, ">=50% upfront deposit requested"),
    ("payment_unknown", 6, "Payment terms not recorded"),
    ("claimed_factory_but_trader", 12, "Claims to be a factory but evidence indicates a trader"),
    ("entity_type_unknown", 5, "Factory vs trader status unknown"),
    ("platform_new", 8, "Less than 1 year on the sourcing platform"),
    ("platform_low_rating", 8, "Platform rating below 4.0"),
]

BANDS = [(75, "Green", "Proceed to sample stage, keeping the listed checks."),
         (50, "Yellow", "Proceed only after the open questions are answered in writing."),
         (0, "Red", "Do not pay. Resolve the red flags or drop this supplier.")]

_ACTIVE = {"存续", "在业", "active", "在营", "正常"}
_PERSONAL_DOMAINS = {"qq.com", "163.com", "126.com", "gmail.com", "hotmail.com",
                     "outlook.com", "yahoo.com", "foxmail.com"}


def band_for(score: int) -> str:
    for floor, label, _ in BANDS:
        if score >= floor:
            return label
    return "Red"


def assess_suppliers(suppliers: list, meta: Optional[dict] = None,
                     reference_year: Optional[int] = None) -> list:
    """Score every supplier as a comparison set (quote deviation needs the median)."""
    meta = meta or {}
    reference_year = reference_year or date.today().year
    required = [str(c).strip() for c in meta.get("required_certifications", []) if str(c).strip()]
    keywords = [str(k).strip().lower() for k in meta.get("product_keywords", []) if str(k).strip()]
    quotes = [s.quote_cny for s in suppliers if s.quote_cny]
    median_quote = statistics.median(quotes) if len(quotes) >= 3 else None
    return [_assess_one(s, median_quote, required, keywords, reference_year) for s in suppliers]


def recommendation(assessments: list) -> Optional[Assessment]:
    """Highest score wins; ties broken by lower quote. Never recommends Red."""
    eligible = [a for a in assessments if a.band != "Red"]
    if not eligible:
        return None
    return sorted(eligible, key=lambda a: (-a.score, a.supplier.quote_cny or float("inf")))[0]


def _assess_one(s, median_quote, required_certs, keywords, reference_year):
    findings = []

    def add(rule, deduction, severity, reason, question=""):
        findings.append(Finding(rule, deduction, severity, reason, question))

    three = {
        "license_name": s.license_name, "shop_name": s.shop_name, "payee_name": s.payee_name,
        "shop_matches_license": names_match(s.shop_name, s.license_name),
        "payee_matches_license": names_match(s.payee_name, s.license_name),
        "payee_matches_shop": names_match(s.payee_name, s.shop_name),
    }
    if three["payee_matches_license"] is False:
        add("three_name_payee_mismatch", 25, "red",
            f"Payee name '{s.payee_name}' does not match the business-licence name "
            f"'{s.license_name}'. Paying a different entity is a classic payment-diversion risk.",
            "Ask for bank-account proof showing the beneficiary name equals the licence name, "
            "or a written explanation + authorisation letter for the different payee.")
    if three["shop_matches_license"] is False:
        add("three_name_shop_mismatch", 10, "yellow",
            f"Shop name '{s.shop_name}' does not match the licence name '{s.license_name}'. "
            "This can be a legitimate brand shop, but it must be explained.",
            "Ask why the shop name differs from the licence name and for the licence copy behind the shop.")
    missing = [label for label, value in
               (("licence", s.license_name), ("shop", s.shop_name), ("payee", s.payee_name))
               if not value]
    if missing:
        add("three_name_missing", min(8 * len(missing), 16), "yellow",
            f"Missing name(s) for the three-name check: {', '.join(missing)}.",
            f"Obtain the missing {', '.join(missing)} name(s) before any payment.")
    if three["shop_matches_license"] and three["payee_matches_license"]:
        add("three_name_match", 0, "positive",
            "Licence, shop and payee names all match after normalisation.")

    status = (s.registration_status or "").strip().lower()
    if status and status not in _ACTIVE:
        add("registration_inactive", 30, "red",
            f"Registration status is '{s.registration_status}', not active.",
            "Confirm current registration status from an official registry extract.")
    age = None
    if s.founded_year:
        age = reference_year - int(s.founded_year)
        if age < 1:
            add("age_under_1", 20, "red", f"Founded in {s.founded_year} (<1 year old).",
                "Ask for trading history, references and why the entity is so new.")
        elif age < 2:
            add("age_under_2", 12, "yellow", f"Founded in {s.founded_year} (about {age} year old).",
                "Ask for trading history and customer references.")
        elif age < 3:
            add("age_under_3", 6, "yellow", f"Founded in {s.founded_year} (about {age} years old).")
        elif age >= 5:
            add("age_established", 0, "positive",
                f"Established {s.founded_year} (about {age} years in business).")
    else:
        add("age_unknown", 8, "yellow", "Founding year unknown.",
            "Obtain the founding date from the business licence.")

    capital = s.registered_capital_cny
    if capital is None:
        add("capital_unknown", 6, "yellow", "Registered capital unknown.",
            "Obtain registered (and, if possible, paid-in) capital from the licence/registry.")
    elif capital < 100_000:
        add("capital_under_100k", 15, "red", f"Registered capital is only CNY {capital:,.0f}.",
            "Ask about paid-in capital and financial capacity for an order of this size.")
    elif capital < 500_000:
        add("capital_under_500k", 8, "yellow", f"Registered capital is CNY {capital:,.0f} (modest).")
    elif capital >= 5_000_000:
        add("capital_solid", 0, "positive", f"Registered capital CNY {capital:,.0f}.")

    if not s.business_scope:
        add("scope_missing", 6, "yellow", "Business scope not recorded.",
            "Record the registered business scope and check it covers this product.")
    elif keywords and not any(k in s.business_scope.lower() for k in keywords):
        add("scope_mismatch", 10, "yellow",
            f"Registered business scope does not mention any product keyword "
            f"({', '.join(keywords)}): '{s.business_scope}'.",
            "Ask how this product falls inside the registered business scope.")

    deviation = None
    if s.quote_cny is None:
        add("quote_missing", 6, "yellow", "No unit quote recorded.",
            "Get a written unit quote at the target quantity, stating what is included.")
    elif median_quote:
        deviation = (s.quote_cny - median_quote) / median_quote * 100
        if deviation <= -35:
            add("quote_far_below_median", 14, "red",
                f"Quote CNY {s.quote_cny:,.2f} is {abs(deviation):.0f}% below the comparison "
                f"median (CNY {median_quote:,.2f}) -- possible bait pricing or a different spec.",
                "Ask for a spec-by-spec breakdown confirming materials, size and packaging at this price.")
        elif deviation <= -20:
            add("quote_below_median", 6, "yellow",
                f"Quote CNY {s.quote_cny:,.2f} is {abs(deviation):.0f}% below the comparison "
                f"median (CNY {median_quote:,.2f}).",
                "Confirm the quote covers the full specification, not a stripped-down variant.")
        elif deviation >= 50:
            add("quote_far_above_median", 8, "yellow",
                f"Quote CNY {s.quote_cny:,.2f} is {deviation:.0f}% above the comparison median "
                f"(CNY {median_quote:,.2f}) -- check for a spec mismatch.",
                "Ask what drives the premium (materials, certification, packaging) in writing.")
        elif deviation >= 30:
            add("quote_above_median", 4, "yellow",
                f"Quote CNY {s.quote_cny:,.2f} is {deviation:.0f}% above the comparison median "
                f"(CNY {median_quote:,.2f}).")

    if s.moq is None:
        add("moq_missing", 5, "yellow", "MOQ not recorded.", "Confirm MOQ per SKU/colour in writing.")
    if s.sample_price_cny is None:
        add("sample_price_missing", 4, "yellow", "Sample price not recorded.",
            "Confirm sample price, sample lead time and whether it is refundable against a bulk order.")
    if s.lead_time_days is None:
        add("lead_time_missing", 5, "yellow", "Lead time not recorded.",
            "Confirm production lead time and what starts the clock (deposit / artwork approval).")
    elif s.lead_time_days <= 3:
        add("lead_time_unrealistic", 10, "yellow",
            f"Lead time of {s.lead_time_days} day(s) is unrealistic for bulk production; "
            "it may refer to stock goods or be a sales claim.",
            "Ask whether goods are in stock or made to order, and for the real production schedule.")
    elif s.lead_time_days > 60:
        add("lead_time_long", 8, "yellow", f"Lead time is {s.lead_time_days} days (>60).")
    elif s.lead_time_days > 45:
        add("lead_time_longish", 4, "yellow", f"Lead time is {s.lead_time_days} days.")

    have = {c.strip().lower() for c in s.certifications}
    if required_certs:
        missing_certs = [c for c in required_certs if c.lower() not in have]
        if missing_certs:
            add("certification_missing", 12, "yellow",
                f"Required certification(s) not evidenced: {', '.join(missing_certs)}.",
                f"Request certificate copies (number, issuer, expiry) for: {', '.join(missing_certs)}.")
        else:
            add("certification_ok", 0, "positive",
                f"Lists required certification(s): {', '.join(required_certs)} (copies still to be sighted).")
    elif not s.certifications:
        add("certification_none", 10, "yellow", "No certifications recorded.",
            "Ask which product/factory certifications exist and request copies.")

    if not s.contact_email and not s.contact_public:
        add("contact_missing", 6, "yellow", "No public contact recorded.",
            "Record a verifiable company contact (domain email / landline / platform shop).")
    elif s.contact_email:
        domain = s.contact_email.rsplit("@", 1)[-1].strip().lower()
        if domain in _PERSONAL_DOMAINS:
            add("contact_personal_email", 5, "yellow",
                f"Contact email uses a personal-style domain ({domain}), not a company domain.",
                "Ask for a company-domain email and cross-check it against the shop/website.")

    terms = (s.payment_terms or "").lower()
    if not terms:
        add("payment_unknown", 6, "yellow", "Payment terms not recorded.",
            "Get payment terms in writing (deposit %, balance trigger, beneficiary name).")
    elif any(k in terms for k in ("western union", "crypto", "usdt", "personal account")):
        add("payment_personal_channel", 25, "red",
            f"Payment terms request a personal / hard-to-reverse channel: '{s.payment_terms}'.",
            "Insist on payment to the licence-name company account via a traceable channel.")
    elif "100%" in terms and any(k in terms for k in ("upfront", "in advance", "prepay")):
        add("payment_full_upfront", 15, "red",
            f"Payment terms require 100% upfront: '{s.payment_terms}'.",
            "Negotiate a deposit/balance split tied to production milestones or inspection.")
    elif any(k in terms for k in ("50%", "60%", "70%")) and ("deposit" in terms or "upfront" in terms):
        add("payment_half_upfront", 6, "yellow", f"High upfront deposit requested: '{s.payment_terms}'.")

    claimed, entity = (s.claimed_type or "").lower(), (s.entity_type or "").lower()
    if claimed == "factory" and entity == "trader":
        add("claimed_factory_but_trader", 12, "yellow",
            "Supplier claims to be a factory, but the recorded evidence indicates a trader.",
            "Ask for factory evidence (production photos/video, equipment, staff) or price as a trader.")
    elif entity in ("", "unknown"):
        add("entity_type_unknown", 5, "yellow", "Factory vs trader status unknown.",
            "Determine whether this is the manufacturer or a trading company.")
    elif entity == "factory":
        add("entity_factory", 0, "positive", "Recorded as a factory (desktop evidence only).")
    elif entity == "trader":
        add("entity_trader", 0, "info",
            "Recorded as a trading company -- not a defect if priced and disclosed as such.")

    if s.platform_years is not None and s.platform_years < 1:
        add("platform_new", 8, "yellow",
            f"Less than 1 year on the sourcing platform ({s.platform_years} year(s)).")
    if s.platform_rating is not None and s.platform_rating < 4.0:
        add("platform_low_rating", 8, "yellow", f"Platform rating is {s.platform_rating} (<4.0).",
            "Review recent negative feedback / dispute history on the platform.")

    score = max(0, 100 - sum(f.deduction for f in findings))
    return Assessment(supplier=s, score=score, band=band_for(score), findings=findings,
                      three_name=three, quote_deviation_pct=deviation, age_years=age)
