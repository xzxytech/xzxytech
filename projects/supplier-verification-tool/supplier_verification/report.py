"""English Markdown + standalone HTML reports for overseas buyers.

Structure follows what sourcing clients actually ask for: a side-by-side
comparison, a red/yellow/green verdict per supplier with reasons, and --
critically -- confirmed facts kept separate from assumptions and open
questions, with the desktop-verification boundary stated up front.
"""
from __future__ import annotations

import html
from datetime import date

from .core import BANDS, SCORING_RULES, recommendation

BOUNDARY = (
    "Desktop verification only -- not a factory audit. This report is based on "
    "public registry/platform information and documents or statements provided "
    "by the suppliers, as recorded in the input data. No site visit, production "
    "inspection, product testing, or legal due diligence was performed. Scores "
    "are a transparent screening aid, not a guarantee of legitimacy, quality, "
    "or delivery. Verify originals (licence, certificates, bank beneficiary) "
    "and order samples before committing to bulk payment."
)

_FIELD_LABELS = [
    ("license_name", "Business-licence name"), ("shop_name", "Shop name (1688/Alibaba)"),
    ("payee_name", "Payee / beneficiary name"), ("founded_year", "Founded"),
    ("registered_capital_cny", "Registered capital (CNY)"),
    ("business_scope", "Business scope"), ("registration_status", "Registration status"),
    ("entity_type", "Entity type"), ("quote_cny", "Unit quote (CNY)"),
    ("moq", "MOQ"), ("sample_price_cny", "Sample price (CNY)"),
    ("lead_time_days", "Lead time (days)"), ("certifications", "Certifications"),
    ("payment_terms", "Payment terms"), ("contact_email", "Contact email"),
]


def _fmt(value):
    if value is None or value == "" or value == []:
        return "—"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value)


def _match_label(value):
    return {True: "Match", False: "MISMATCH", None: "Unknown"}[value]


def _facts_split(supplier):
    """(confirmed, claimed) -- only fields the researcher marked verified
    against a source count as confirmed facts; the rest is supplier-claimed."""
    confirmed, claimed = [], []
    for field_name, label in _FIELD_LABELS:
        value = getattr(supplier, field_name)
        if value in (None, "", []):
            continue
        (confirmed if field_name in supplier.verified_fields else claimed).append(
            f"{label}: {_fmt(value)}")
    return confirmed, claimed


def _synthetic_banner(meta):
    if meta.get("synthetic"):
        return ("SYNTHETIC EXAMPLE DATA: all companies, prices and contacts in this "
                "report are fictional and were created only to demonstrate the tool. "
                "This is not a client case study.")
    return ""


def render_markdown(meta, assessments, generated=None) -> str:
    generated = generated or date.today().isoformat()
    product = meta.get("product", "Unspecified product")
    rec = recommendation(assessments)
    lines = [f"# China Supplier Verification Report — {product}", "",
             f"Generated: {generated} · Suppliers compared: {len(assessments)}"
             + (f" · Target quantity: {meta['quantity']}" if meta.get("quantity") else "")
             + (f" · Buyer market: {meta['buyer_country']}" if meta.get("buyer_country") else ""),
             ""]
    banner = _synthetic_banner(meta)
    if banner:
        lines += [f"> **{banner}**", ""]
    lines += [f"> **Scope & limits.** {BOUNDARY}", "",
              "## Executive summary", ""]
    if rec:
        lines.append(
            f"**Recommended next step:** start sampling with **{rec.supplier.company_name}** "
            f"({rec.band}, score {rec.score}/100"
            + (f", quote CNY {_fmt(rec.supplier.quote_cny)}" if rec.supplier.quote_cny else "")
            + "), after closing its open questions below. "
            "This is a screening recommendation, not a purchase guarantee.")
    else:
        lines.append("**Recommended next step:** none of the compared suppliers clears the "
                     "Red band. Do not pay any of them yet; resolve the red flags or source "
                     "additional suppliers.")
    lines += ["", "## Comparison table", "",
              "| Supplier | Score | Band | Quote (CNY) | vs median | MOQ | Sample (CNY) | "
              "Lead (days) | Founded | Capital (CNY) | Type |",
              "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for a in sorted(assessments, key=lambda x: -x.score):
        s = a.supplier
        dev = f"{a.quote_deviation_pct:+.0f}%" if a.quote_deviation_pct is not None else "—"
        lines.append(
            f"| {s.company_name} | {a.score} | {a.band} | {_fmt(s.quote_cny)} | {dev} | "
            f"{_fmt(s.moq)} | {_fmt(s.sample_price_cny)} | {_fmt(s.lead_time_days)} | "
            f"{_fmt(s.founded_year)} | {_fmt(s.registered_capital_cny)} | {_fmt(s.entity_type)} |")
    lines += ["", "Bands: " + " · ".join(f"**{label}** ≥{floor} — {desc}"
                                         for floor, label, desc in BANDS), ""]

    for a in sorted(assessments, key=lambda x: -x.score):
        s = a.supplier
        confirmed, claimed = _facts_split(s)
        lines += [f"## {s.company_name} — {a.band} ({a.score}/100)", "",
                  "### Three-name consistency check", "",
                  "| Name | Value | vs licence |", "|---|---|---|",
                  f"| Business licence | {_fmt(s.license_name)} | — |",
                  f"| Shop (1688/Alibaba) | {_fmt(s.shop_name)} | {_match_label(a.three_name['shop_matches_license'])} |",
                  f"| Payee / beneficiary | {_fmt(s.payee_name)} | {_match_label(a.three_name['payee_matches_license'])} |",
                  "", "### Confirmed facts (checked against a recorded source)", ""]
        lines += [f"- {item}" for item in confirmed] or ["- None recorded as verified."]
        if s.sources:
            lines.append(f"- Sources recorded: {'; '.join(s.sources)}")
        lines += ["", "### Assumptions / supplier-claimed (not independently verified)", ""]
        lines += [f"- {item}" for item in claimed] or ["- None."]
        lines += ["- Registered capital is taken at face value; paid-in capital is unknown "
                  "unless listed under confirmed facts.",
                  "- Quotes are assumed to cover the same specification; confirm spec, "
                  "packaging and Incoterms before comparing final landed cost.",
                  "", "### Risk findings (every deduction, with its reason)", ""]
        deductions = [f for f in a.findings if f.deduction]
        if deductions:
            lines += ["| Points | Severity | Reason |", "|---:|---|---|"]
            lines += [f"| -{f.deduction} | {f.severity} | {f.reason} |" for f in deductions]
        else:
            lines.append("No deductions under the published scoring rules.")
        if a.positives:
            lines += ["", "Positive signals: " + "; ".join(a.positives)]
        lines += ["", "### Open questions to close before payment", ""]
        lines += [f"{i}. {q}" for i, q in enumerate(a.open_questions, 1)] or \
                 ["1. Sight original licence/certificate copies and confirm bank beneficiary."]
        if s.notes:
            lines += ["", f"Researcher notes: {s.notes}"]
        lines.append("")

    lines += ["## How the score works", "",
              "Each supplier starts at 100. Published rules deduct points; the band is "
              "Green ≥75, Yellow 50–74, Red <50. Quote deviation is measured against the "
              "median quote of the compared set (needs ≥3 quotes). Full rule list:", "",
              "| Rule | Points | Meaning |", "|---|---:|---|"]
    lines += [f"| `{rule}` | -{pts} | {desc} |" for rule, pts, desc in SCORING_RULES]
    lines += ["", "---",
              "Generated with the open-source China Supplier Verification Report Generator "
              "(self-built tool; synthetic examples are labelled as such and are not client work)."]
    return "\n".join(lines) + "\n"


_BAND_COLORS = {"Green": "#137333", "Yellow": "#b06000", "Red": "#a50e0e"}


def render_html(meta, assessments, generated=None) -> str:
    md = render_markdown(meta, assessments, generated)
    # Small, dependency-free Markdown subset renderer sufficient for our own
    # generated report (headings, tables, lists, blockquotes, bold, code).
    out, in_table, in_list = [], False, False

    def inline(text):
        text = html.escape(text)
        text = text.replace("**", "\x01")
        parts = text.split("\x01")
        text = "".join(p if i % 2 == 0 else f"<strong>{p}</strong>"
                       for i, p in enumerate(parts))
        return text.replace("`", "")

    for raw in md.splitlines():
        line = raw.rstrip()
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            tag = "th" if not in_table else "td"
            if not in_table:
                out.append("<table>")
                in_table = True
            out.append("<tr>" + "".join(f"<{tag}>{inline(c)}</{tag}>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        if line.startswith("- ") or (line[:2].rstrip(".").isdigit() and ". " in line[:5]):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(line.split(' ', 1)[1])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("## "):
            title = line[3:]
            badge = ""
            for band, color in _BAND_COLORS.items():
                if f"— {band} (" in title:
                    badge = (f' <span style="background:{color};color:#fff;'
                             f'padding:2px 8px;border-radius:10px;font-size:13px">{band}</span>')
            out.append(f"<h2>{inline(title)}{badge}</h2>")
        elif line.startswith("### "):
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.startswith("# "):
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{inline(line[2:])}</blockquote>")
        elif line == "---":
            out.append("<hr>")
        elif line:
            out.append(f"<p>{inline(line)}</p>")
    if in_table:
        out.append("</table>")
    if in_list:
        out.append("</ul>")
    title = html.escape(f"China Supplier Verification Report — {meta.get('product', '')}")
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{title}</title><style>"
            "body{font-family:system-ui,Arial,sans-serif;max-width:960px;margin:32px auto;"
            "padding:0 16px;color:#1a1a1a;line-height:1.5}"
            "table{border-collapse:collapse;width:100%;margin:12px 0;font-size:14px}"
            "th,td{border:1px solid #ccc;padding:6px 8px;text-align:left;vertical-align:top}"
            "th{background:#f1f3f4}blockquote{background:#fef7e0;border-left:4px solid #b06000;"
            "padding:10px 14px;margin:12px 0}h2{margin-top:32px}"
            "@media print{body{margin:0}}</style></head><body>"
            + "\n".join(out) + "</body></html>\n")
