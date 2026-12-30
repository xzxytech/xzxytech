"""Core logic for the B2B Lead List Builder & Validator.

Design principles
-----------------
* Company-level, public information only. Personal columns found in the
  input (person names, personal/work emails, direct phone numbers, personal
  profile URLs) are dropped, never carried into the output.
* No scraping, no email guessing, no enrichment calls. The tool cleans and
  validates what the client already supplied; the only optional network
  activity is a single status check of each client-supplied homepage
  (``--check-live``, off by default).
* Deterministic, explainable rules: every score and grade ships with the
  reasons that produced it, so a client can audit any row.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import urlparse

__all__ = [
    "CANONICAL_FIELDS",
    "OUTPUT_FIELDS",
    "LeadRecord",
    "PipelineResult",
    "normalize_company_name",
    "extract_domain",
    "validate_domain",
    "normalize_website",
    "normalize_country",
    "normalize_company_size",
    "completeness_score",
    "grade_record",
    "read_input_csv",
    "deduplicate",
    "run_pipeline",
    "write_csv",
    "check_homepage_live",
]

# --------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------

CANONICAL_FIELDS = [
    "company_name",
    "website",
    "industry",
    "country",
    "city",
    "company_size",
    "contact_page",
    "source_url",
    "notes",
]

# Header aliases seen in real client spreadsheets -> canonical field.
HEADER_ALIASES: dict[str, str] = {
    "company": "company_name",
    "company name": "company_name",
    "company_name": "company_name",
    "business name": "company_name",
    "organization": "company_name",
    "organisation": "company_name",
    "account name": "company_name",
    "website": "website",
    "company website": "website",
    "web site": "website",
    "url": "website",
    "homepage": "website",
    "domain": "website",
    "industry": "industry",
    "industry / business category": "industry",
    "business category": "industry",
    "sector": "industry",
    "vertical": "industry",
    "trade": "industry",
    "country": "country",
    "company country": "country",
    "location country": "country",
    "city": "city",
    "location city": "city",
    "company city": "city",
    "company size": "company_size",
    "company_size": "company_size",
    "size": "company_size",
    "employees": "company_size",
    "employee count": "company_size",
    "headcount": "company_size",
    "staff count": "company_size",
    "contact page": "contact_page",
    "contact_page": "contact_page",
    "public contact page": "contact_page",
    "contact url": "contact_page",
    "contact us": "contact_page",
    "source": "source_url",
    "source url": "source_url",
    "source_url": "source_url",
    "source link": "source_url",
    "evidence url": "source_url",
    "notes": "notes",
    "note": "notes",
    "comments": "notes",
}

# Personal-data columns: dropped on sight (compliance boundary).
PERSONAL_HEADERS = {
    "email", "e-mail", "business email", "work email", "personal email",
    "contact email", "email address", "first name", "last name",
    "full name", "contact name", "contact person", "decision maker",
    "decision-maker", "job title", "title", "designation", "phone",
    "phone number", "mobile", "direct phone", "linkedin profile",
    "personal linkedin", "contact linkedin",
}

OUTPUT_FIELDS = [
    "company_name",
    "website",
    "domain",
    "industry",
    "country",
    "city",
    "company_size",
    "contact_page",
    "source_url",
    "completeness_score",
    "confidence_grade",
    "grade_reasons",
    "missing_fields",
    "issues",
    "merged_from_rows",
    "verification_date",
    "verification_method",
    "http_status",
    "notes",
]

# Weighted completeness: sums to 100. Website + name dominate because a row
# without them cannot be researched or contacted via public channels.
FIELD_WEIGHTS: dict[str, int] = {
    "company_name": 20,
    "website": 20,
    "industry": 12,
    "country": 10,
    "city": 6,
    "company_size": 10,
    "contact_page": 12,
    "source_url": 10,
}

# Domains that are platforms/directories, not a company's own website.
# They never act as a deduplication key and they cap the confidence grade.
GENERIC_DOMAINS = {
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com",
    "x.com", "youtube.com", "gmail.com", "yahoo.com", "hotmail.com",
    "outlook.com", "wixsite.com", "wordpress.com", "blogspot.com",
    "google.com", "maps.google.com", "yelp.com", "tripadvisor.com",
    "crunchbase.com", "glassdoor.com", "indeed.com", "alibaba.com",
}

LEGAL_SUFFIXES = [
    "s.a. de c.v.", "pte. ltd.", "pte ltd", "pvt. ltd.", "pvt ltd",
    "sdn. bhd.", "sdn bhd", "co., ltd.", "co. ltd.", "company limited",
    "limited", "ltd.", "ltd", "llc", "l.l.c.", "inc.", "inc",
    "incorporated", "corp.", "corp", "corporation", "gmbh", "ag", "kg",
    "kgaa", "b.v.", "bv", "n.v.", "nv", "s.a.", "sa", "sarl", "sas",
    "s.r.l.", "srl", "s.p.a.", "spa", "plc", "pty", "kk", "gk",
    "oy", "ab", "as", "a/s", "s.a.s.", "lda", "llp", "lp", "pc",
    "holdings", "holding", "group",
]

_COUNTRY_ALIASES = {
    "usa": ("United States", "US"), "u.s.a.": ("United States", "US"),
    "us": ("United States", "US"), "united states": ("United States", "US"),
    "united states of america": ("United States", "US"),
    "america": ("United States", "US"),
    "uk": ("United Kingdom", "GB"), "u.k.": ("United Kingdom", "GB"),
    "united kingdom": ("United Kingdom", "GB"),
    "great britain": ("United Kingdom", "GB"),
    "england": ("United Kingdom", "GB"),
    "uae": ("United Arab Emirates", "AE"),
    "united arab emirates": ("United Arab Emirates", "AE"),
    "deutschland": ("Germany", "DE"), "germany": ("Germany", "DE"),
    "france": ("France", "FR"), "canada": ("Canada", "CA"),
    "australia": ("Australia", "AU"), "india": ("India", "IN"),
    "china": ("China", "CN"), "singapore": ("Singapore", "SG"),
    "netherlands": ("Netherlands", "NL"), "holland": ("Netherlands", "NL"),
    "spain": ("Spain", "ES"), "italy": ("Italy", "IT"),
    "japan": ("Japan", "JP"), "brazil": ("Brazil", "BR"),
    "mexico": ("Mexico", "MX"), "ireland": ("Ireland", "IE"),
    "poland": ("Poland", "PL"), "sweden": ("Sweden", "SE"),
    "norway": ("Norway", "NO"), "denmark": ("Denmark", "DK"),
    "finland": ("Finland", "FI"), "belgium": ("Belgium", "BE"),
    "switzerland": ("Switzerland", "CH"), "austria": ("Austria", "AT"),
    "portugal": ("Portugal", "PT"), "new zealand": ("New Zealand", "NZ"),
    "south africa": ("South Africa", "ZA"),
    "south korea": ("South Korea", "KR"), "korea": ("South Korea", "KR"),
    "philippines": ("Philippines", "PH"), "vietnam": ("Vietnam", "VN"),
    "indonesia": ("Indonesia", "ID"), "malaysia": ("Malaysia", "MY"),
    "thailand": ("Thailand", "TH"), "turkey": ("Turkey", "TR"),
    "israel": ("Israel", "IL"), "egypt": ("Egypt", "EG"),
    "nigeria": ("Nigeria", "NG"), "kenya": ("Kenya", "KE"),
    "argentina": ("Argentina", "AR"), "chile": ("Chile", "CL"),
    "colombia": ("Colombia", "CO"), "peru": ("Peru", "PE"),
}

_PLACEHOLDERS = {
    "", "-", "--", "n/a", "na", "none", "null", "unknown", "tbd", "?",
    "not available", "not provided", "missing",
}

_DOMAIN_RE = re.compile(
    r"^(?=.{4,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)"
    r"(\.(?!-)[a-z0-9-]{1,63}(?<!-))*\.[a-z]{2,24}$"
)


def _clean(value: object) -> str:
    if value is None:
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip()
    if text.casefold() in _PLACEHOLDERS:
        return ""
    return text


# --------------------------------------------------------------------------
# Normalization & validation
# --------------------------------------------------------------------------

def normalize_company_name(raw: str) -> str:
    """Return a match key: ASCII-folded, lowercased, legal suffix stripped.

    ``"Acme Widgets, Inc."`` and ``"ACME WIDGETS"`` -> ``"acme widgets"``.
    The display name is never altered; this key is only for matching.
    """
    text = unicodedata.normalize("NFKD", _clean(raw))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Strip legal suffixes longest-first, repeatedly ("... Holdings Ltd").
    changed = True
    while changed and text:
        changed = False
        for suffix in sorted(LEGAL_SUFFIXES, key=len, reverse=True):
            key = re.sub(r"[^a-z0-9 ]+", " ", suffix.casefold())
            key = re.sub(r"\s+", " ", key).strip()
            if text == key:
                text = ""
                changed = True
                break
            if text.endswith(" " + key):
                text = text[: -(len(key) + 1)].strip()
                changed = True
                break
    return text


def extract_domain(raw: str) -> str:
    """Extract the registrable-looking host from a messy website value."""
    text = _clean(raw).strip("<>\"'")
    if not text:
        return ""
    # Take the first token if someone pasted "example.com (main site)".
    text = text.split()[0].strip(",;")
    if "@" in text and "://" not in text:
        # An email address pasted into the website column: keep only the
        # domain part so no personal address survives into the output.
        text = text.rsplit("@", 1)[-1]
    candidate = text if "://" in text else "//" + text
    host = (urlparse(candidate).hostname or "").casefold().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def validate_domain(domain: str) -> list[str]:
    """Return a list of format problems (empty list = valid)."""
    if not domain:
        return ["missing"]
    problems: list[str] = []
    if "_" in domain:
        problems.append("underscore in domain")
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", domain):
        problems.append("IP address, not a domain")
        return problems
    if "." not in domain:
        problems.append("no TLD")
    elif not _DOMAIN_RE.match(domain):
        problems.append("invalid domain format")
    if domain in GENERIC_DOMAINS or any(
        domain.endswith("." + g) for g in GENERIC_DOMAINS
    ):
        problems.append("platform/directory domain, not company website")
    return problems


def normalize_website(raw: str) -> tuple[str, str, list[str]]:
    """Return (normalized_url, domain, problems)."""
    domain = extract_domain(raw)
    if not domain:
        return "", "", ["missing"] if not _clean(raw) else ["unparseable website"]
    problems = validate_domain(domain)
    hard = [p for p in problems if "platform" not in p]
    url = "" if hard else f"https://{domain}"
    return url, domain, problems


def _normalize_url_field(raw: str) -> str:
    text = _clean(raw)
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    parsed = urlparse(text)
    if not parsed.hostname:
        return ""
    return text


def normalize_country(raw: str) -> str:
    text = _clean(raw)
    if not text:
        return ""
    hit = _COUNTRY_ALIASES.get(text.casefold())
    if hit:
        return f"{hit[0]} ({hit[1]})"
    if re.fullmatch(r"[A-Za-z]{2}", text):
        return text.upper()
    return text.title()


_SIZE_BUCKETS = [
    (1, 10, "1-10"), (11, 50, "11-50"), (51, 200, "51-200"),
    (201, 500, "201-500"), (501, 1000, "501-1,000"),
    (1001, 5000, "1,001-5,000"), (5001, 10000, "5,001-10,000"),
    (10001, None, "10,001+"),
]


def normalize_company_size(raw: str) -> str:
    """Normalize headcount text to a standard bucket when parseable."""
    text = _clean(raw)
    if not text:
        return ""
    lowered = text.casefold().replace(",", "")
    numbers = [int(n) for n in re.findall(r"\d+", lowered)]
    if not numbers:
        return text
    if "+" in text or "over" in lowered or "more than" in lowered:
        low = numbers[0]
        for lo, hi, label in _SIZE_BUCKETS:
            if lo >= low:
                return label
        return "10,001+"
    if len(numbers) >= 2:
        lo, hi = min(numbers[:2]), max(numbers[:2])
        for blo, bhi, label in _SIZE_BUCKETS:
            if bhi is not None and lo >= blo and hi <= bhi:
                return label
        return f"{lo:,}-{hi:,}"
    n = numbers[0]
    for lo, hi, label in _SIZE_BUCKETS:
        if lo <= n and (hi is None or n <= hi):
            return label
    return text


# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------

@dataclass
class LeadRecord:
    fields: dict[str, str]
    source_rows: list[int] = field(default_factory=list)  # 1-based data rows
    domain: str = ""
    domain_problems: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    http_status: str = ""

    @property
    def name_key(self) -> str:
        return normalize_company_name(self.fields.get("company_name", ""))

    @property
    def country_key(self) -> str:
        return self.fields.get("country", "").casefold()

    @property
    def has_valid_own_domain(self) -> bool:
        return bool(self.domain) and not self.domain_problems

    def completeness(self) -> int:
        return completeness_score(self.fields)


def completeness_score(fields: dict[str, str]) -> int:
    """Weighted 0-100 score of populated canonical fields."""
    return sum(w for f, w in FIELD_WEIGHTS.items() if _clean(fields.get(f, "")))


def grade_record(record: LeadRecord) -> tuple[str, list[str]]:
    """Confidence grade A/B/C with human-readable reasons.

    A: complete (>=80), own valid domain, and a source link to audit.
    B: usable (>=55) with a name and a website or source, but gaps remain.
    C: everything else — needs manual research before outreach.
    A platform/directory domain or an invalid domain caps the grade at B/C.
    """
    score = record.completeness()
    reasons: list[str] = [f"completeness {score}/100"]
    has_source = bool(record.fields.get("source_url"))
    has_contact = bool(record.fields.get("contact_page"))
    if record.has_valid_own_domain:
        reasons.append("valid company domain")
    elif record.domain:
        reasons.append("domain issue: " + "; ".join(record.domain_problems))
    else:
        reasons.append("no website/domain")
    reasons.append("source link present" if has_source else "no source link")
    if has_contact:
        contact_domain = extract_domain(record.fields["contact_page"])
        if contact_domain and record.domain and (
            contact_domain == record.domain
            or contact_domain.endswith("." + record.domain)
        ):
            reasons.append("contact page on company domain")
        else:
            reasons.append("contact page present (different domain)")

    if score >= 80 and record.has_valid_own_domain and has_source:
        return "A", reasons
    if (
        score >= 55
        and record.fields.get("company_name")
        and (record.fields.get("website") or has_source)
        and "invalid domain format" not in record.domain_problems
        and "IP address, not a domain" not in record.domain_problems
    ):
        return "B", reasons
    return "C", reasons


def _build_record(raw: dict[str, str], row_number: int) -> LeadRecord:
    fields = {f: _clean(raw.get(f, "")) for f in CANONICAL_FIELDS}
    issues: list[str] = []

    url, domain, problems = normalize_website(fields["website"])
    if fields["website"] and not url:
        issues.append(f"website dropped ({'; '.join(problems)}): {fields['website']}")
    fields["website"] = url
    fields["country"] = normalize_country(fields["country"])
    fields["company_size"] = normalize_company_size(fields["company_size"])
    if fields["industry"]:
        fields["industry"] = fields["industry"].strip(" .")
    for url_field in ("contact_page", "source_url"):
        normalized = _normalize_url_field(fields[url_field])
        if fields[url_field] and not normalized:
            issues.append(f"{url_field} dropped (unparseable): {fields[url_field]}")
        fields[url_field] = normalized
    # A contact page that is actually an email address must not survive.
    if "@" in fields["contact_page"]:
        fields["contact_page"] = ""
        issues.append("contact_page dropped (contained an email address)")

    return LeadRecord(
        fields=fields,
        source_rows=[row_number],
        domain=domain if url else domain,
        domain_problems=problems if domain else (["missing"] if not url else []),
        issues=issues,
    )


# --------------------------------------------------------------------------
# Input
# --------------------------------------------------------------------------

@dataclass
class InputData:
    records: list[LeadRecord]
    dropped_personal_columns: list[str]
    unmapped_columns: list[str]
    total_rows: int
    blank_rows: int


def read_input_csv(source: str | Path | io.TextIOBase) -> InputData:
    """Read a messy client CSV, mapping headers and dropping personal data."""
    if isinstance(source, (str, Path)):
        text = Path(source).read_text(encoding="utf-8-sig", errors="replace")
        handle: io.TextIOBase = io.StringIO(text)
    else:
        handle = source
    # Sniff delimiter (comma / semicolon / tab) from the header line.
    sample = handle.read(8192)
    handle.seek(0)
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    if not sample.strip():
        raise ValueError(
            "input CSV is empty. Expected a header row such as: "
            "Company Name, Website, Industry, Country, City, Employees, "
            "Contact Page, Source URL"
        )
    reader = csv.DictReader(handle, dialect=dialect)
    if not reader.fieldnames or not any(h and h.strip() for h in reader.fieldnames):
        raise ValueError(
            "input CSV has no header row. Expected headers such as: "
            "Company Name, Website, Industry, Country"
        )

    mapping: dict[str, str] = {}
    dropped_personal: list[str] = []
    unmapped: list[str] = []
    for header in reader.fieldnames:
        if header is None:
            continue
        key = re.sub(r"\s+", " ", header.strip().casefold())
        if key in PERSONAL_HEADERS:
            dropped_personal.append(header.strip())
        elif key in HEADER_ALIASES:
            mapping[header] = HEADER_ALIASES[key]
        elif key:
            unmapped.append(header.strip())

    if not mapping:
        raise ValueError(
            "none of the CSV headers were recognized "
            f"(found: {', '.join(h for h in reader.fieldnames if h)}). "
            "Rename columns to e.g. Company Name, Website, Industry, "
            "Country, City, Employees, Contact Page, Source URL."
        )

    records: list[LeadRecord] = []
    total = blank = 0
    for i, row in enumerate(reader, start=1):
        total += 1
        raw = {mapping[h]: (row.get(h) or "") for h in mapping}
        if not any(_clean(v) for v in raw.values()):
            blank += 1
            continue
        records.append(_build_record(raw, i))
    return InputData(records, dropped_personal, unmapped, total, blank)


# --------------------------------------------------------------------------
# Deduplication (union-find over deterministic keys, then survivorship merge)
# --------------------------------------------------------------------------

def _is_mergeable_domain(record: LeadRecord) -> bool:
    return bool(record.domain) and not any(
        "platform" in p or "invalid" in p or "IP address" in p
        for p in record.domain_problems
    )


def deduplicate(records: list[LeadRecord]) -> tuple[list[LeadRecord], list[dict]]:
    """Merge duplicates by (a) same own-domain, (b) same normalized
    name + country. Returns (merged_records, merge_log).

    Survivorship: the most complete record is the base; empty fields are
    filled from the other rows; conflicting non-empty values are logged,
    never silently overwritten; all source links are preserved.
    """
    parent = list(range(len(records)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_domain: dict[str, int] = {}
    by_name_country: dict[tuple[str, str], int] = {}
    for idx, rec in enumerate(records):
        if _is_mergeable_domain(rec):
            if rec.domain in by_domain:
                union(idx, by_domain[rec.domain])
            else:
                by_domain[rec.domain] = idx
        if rec.name_key and rec.country_key:
            key = (rec.name_key, rec.country_key)
            if key in by_name_country:
                other = records[by_name_country[key]]
                # Do not merge same-name rows whose own domains conflict:
                # they are likely sister companies in the same country.
                if not (
                    _is_mergeable_domain(rec)
                    and _is_mergeable_domain(other)
                    and rec.domain != other.domain
                ):
                    union(idx, by_name_country[key])
            else:
                by_name_country[key] = idx

    groups: dict[int, list[int]] = {}
    for idx in range(len(records)):
        groups.setdefault(find(idx), []).append(idx)

    merged: list[LeadRecord] = []
    merge_log: list[dict] = []
    for indices in groups.values():
        members = [records[i] for i in indices]
        if len(members) == 1:
            merged.append(members[0])
            continue
        members_sorted = sorted(
            members, key=lambda r: (-r.completeness(), r.source_rows[0])
        )
        base = members_sorted[0]
        fields = dict(base.fields)
        conflicts: list[str] = []
        source_links: list[str] = []
        for member in members_sorted:
            for f in CANONICAL_FIELDS:
                value = member.fields.get(f, "")
                if not value:
                    continue
                if f == "source_url":
                    if value not in source_links:
                        source_links.append(value)
                    continue
                if not fields.get(f):
                    fields[f] = value
                elif fields[f].casefold() != value.casefold() and f not in (
                    "company_name", "website", "notes",
                ):
                    conflicts.append(f"{f}: kept '{fields[f]}', also saw '{value}'")
        fields["source_url"] = " ; ".join(source_links)
        notes = [m.fields["notes"] for m in members_sorted if m.fields["notes"]]
        fields["notes"] = " | ".join(dict.fromkeys(notes))

        url, domain, problems = normalize_website(fields["website"])
        fields["website"] = url
        record = LeadRecord(
            fields=fields,
            source_rows=sorted(r for m in members for r in m.source_rows),
            domain=domain,
            domain_problems=problems if domain else ["missing"],
            issues=[i for m in members for i in m.issues] + conflicts,
        )
        merged.append(record)
        merge_log.append({
            "company_name": fields["company_name"],
            "domain": domain,
            "merged_rows": record.source_rows,
            "kept_row": base.source_rows[0],
            "conflicts": conflicts,
        })

    merged.sort(key=lambda r: (r.name_key or "~", r.domain))
    return merged, merge_log


# --------------------------------------------------------------------------
# Optional live check (client-supplied homepage only, one request)
# --------------------------------------------------------------------------

def check_homepage_live(url: str, timeout: float = 8.0) -> str:
    """Return the HTTP status of one client-supplied homepage.

    A single HEAD request (GET fallback on 405/501). No crawling, no link
    following beyond the server's own redirect, identifiable user agent.
    """
    if not url:
        return ""
    headers = {"User-Agent": "b2b-lead-list-validator/1.0 (homepage status check)"}
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(url, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return str(response.status)
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code in (405, 501):
                continue
            return str(exc.code)
        except Exception as exc:  # DNS, TLS, timeout, ...
            return f"unreachable ({type(exc).__name__})"
    return "unreachable"


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------

@dataclass
class PipelineResult:
    rows: list[dict[str, str]]
    summary: dict
    merge_log: list[dict]


def run_pipeline(
    source: str | Path | io.TextIOBase,
    *,
    check_live: bool = False,
    verified_date: Optional[date] = None,
    live_checker: Callable[[str], str] = check_homepage_live,
) -> PipelineResult:
    data = read_input_csv(source)
    merged, merge_log = deduplicate(data.records)
    vdate = (verified_date or date.today()).isoformat()
    method = (
        "format/domain checks + homepage HTTP status"
        if check_live
        else "format/domain checks (no live request)"
    )

    rows: list[dict[str, str]] = []
    grade_counts = {"A": 0, "B": 0, "C": 0}
    for record in merged:
        if check_live and record.fields.get("website"):
            record.http_status = live_checker(record.fields["website"])
        grade, reasons = grade_record(record)
        if check_live and record.http_status:
            if record.http_status.startswith("2") or record.http_status.startswith("3"):
                reasons.append(f"homepage HTTP {record.http_status}")
            else:
                reasons.append(f"homepage check: {record.http_status}")
                if grade == "A":
                    grade = "B"
                    reasons.append("grade capped at B (homepage not reachable)")
        grade_counts[grade] += 1
        missing = [f for f in FIELD_WEIGHTS if not record.fields.get(f)]
        rows.append({
            "company_name": record.fields["company_name"],
            "website": record.fields["website"],
            "domain": record.domain,
            "industry": record.fields["industry"],
            "country": record.fields["country"],
            "city": record.fields["city"],
            "company_size": record.fields["company_size"],
            "contact_page": record.fields["contact_page"],
            "source_url": record.fields["source_url"],
            "completeness_score": str(record.completeness()),
            "confidence_grade": grade,
            "grade_reasons": "; ".join(reasons),
            "missing_fields": ", ".join(missing),
            "issues": "; ".join(dict.fromkeys(record.issues)),
            "merged_from_rows": ", ".join(str(r) for r in record.source_rows)
            if len(record.source_rows) > 1 else "",
            "verification_date": vdate,
            "verification_method": method,
            "http_status": record.http_status,
            "notes": record.fields["notes"],
        })

    summary = {
        "input_rows": data.total_rows,
        "blank_rows_skipped": data.blank_rows,
        "records_after_dedupe": len(rows),
        "duplicates_merged": data.total_rows - data.blank_rows - len(rows),
        "duplicate_groups": len(merge_log),
        "grade_counts": grade_counts,
        "average_completeness": round(
            sum(int(r["completeness_score"]) for r in rows) / len(rows), 1
        ) if rows else 0,
        "dropped_personal_columns": data.dropped_personal_columns,
        "unmapped_columns_ignored": data.unmapped_columns,
        "live_check": check_live,
        "verification_date": vdate,
    }
    return PipelineResult(rows=rows, summary=summary, merge_log=merge_log)


def write_csv(rows: Iterable[dict[str, str]], dest: str | Path) -> None:
    with open(dest, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({f: row.get(f, "") for f in OUTPUT_FIELDS})
