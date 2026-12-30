"""Workbook sheets and the Markdown review report.

Both outputs are templates for a human reviewer: the tool fills in the
claim, its type, its risk grade with reasons, and the kind of source to
check; the reviewer fills in status, verdict and evidence. Nothing in
either output asserts that a claim is true or false.
"""

from __future__ import annotations

import csv
import io

from .core import STATUS_OPTIONS, VERDICT_OPTIONS, Claim, prioritised, summarise
from .xlsx_writer import Sheet

CLAIM_HEADERS = [
    "ID",
    "Claim (original wording)",
    "Type",
    "Risk",
    "Risk score",
    "Why flagged",
    "Suggested source to check",
    "Status",
    "Verdict",
    "Evidence URL",
    "Evidence date",
    "Reviewer",
    "Notes",
    "Source location",
]

RULE_ROWS = [
    ["Specific percentage (e.g. 37%)", "35", "High", "official statistics / original dataset + methodology"],
    ["Specific money amount / price", "35", "High", "official pricing page (dated) or company filing"],
    ["Medical / health wording", "35", "High", "peer-reviewed paper / systematic review; regulator or guideline"],
    ["Financial wording", "35", "High", "company filing / annual report; regulator or exchange data"],
    ["Legal / regulatory wording", "35", "High", "statute, regulation or regulator guidance (primary text)"],
    ["Absolute / superlative (always, never, best, #1, guaranteed)", "35", "High", "primary evidence + deliberate counterexample search"],
    ["Ranking (top 10, ranked #3)", "30", "High", "the ranking itself: publisher, methodology, date"],
    ["Specific number / quantity", "25", "High", "original dataset or official statistics release"],
    ["Specific date or year", "25", "High", "primary announcement, filing or archive record"],
    ["Attributed claim (studies show, according to…)", "20", "Medium*", "the cited study/report itself, not coverage of it"],
    ["Comparison (faster than, cheaper than)", "15", "Medium*", "both sides, same basis and date"],
    ["Prediction / forecast", "15", "Medium*", "forecaster's report: assumptions, horizon, date"],
    ["Vague quantity (most, significantly)", "10", "Medium", "a source with the actual count and denominator"],
    ["Vague date (last year, recently)", "10", "Medium", "a dated primary record"],
    ["Named entity (person, company, product, place)", "10", "Medium", "official company / organisation page or filing"],
    ["No signal (hand-listed general assertion)", "0", "Low", "the primary source closest to the claim"],
]

BOUNDARY = (
    "This workbook structures human verification; it does not verify truth "
    "automatically. Risk grades say how dangerous a claim is to publish "
    "unchecked, not whether it is right. A claim is only checked when a "
    "reviewer has opened a primary source and recorded the verdict and "
    "evidence link."
)


def _claim_row(claim: Claim) -> list[str]:
    return [
        claim.claim_id,
        claim.text,
        "; ".join(claim.types),
        claim.risk,
        str(claim.risk_score),
        "; ".join(claim.reasons),
        "; ".join(claim.suggested_sources),
        claim.status or "Not checked",
        claim.verdict,
        claim.evidence_url,
        claim.evidence_date,
        claim.reviewer,
        claim.notes,
        claim.source_location,
    ]


def build_sheets(
    claims: list[Claim],
    *,
    title: str,
    input_name: str,
    generated_on: str,
    duplicates_removed: int = 0,
) -> list[Sheet]:
    summary = summarise(claims, duplicates_removed)
    claims_sheet = Sheet(
        name="Claims",
        headers=CLAIM_HEADERS,
        rows=[_claim_row(c) for c in claims],
        widths=[8, 62, 24, 10, 11, 46, 42, 16, 20, 34, 14, 14, 30, 15],
        wrap_columns={1, 2, 5, 6, 9, 12},
        colour_columns={3: {"High": "high", "Medium": "medium", "Low": "low"}},
        dropdowns={7: STATUS_OPTIONS, 8: VERDICT_OPTIONS},
    )

    type_lines = "; ".join(f"{k}: {v}" for k, v in summary["by_type"].items()) or "—"
    status_lines = "; ".join(f"{k}: {v}" for k, v in summary["by_status"].items()) or "—"
    summary_rows = [
        ["Title", title],
        ["Input", input_name],
        ["Generated", generated_on],
        ["Claims extracted", str(summary["total"])],
        ["Duplicate claims removed", str(summary["duplicates_removed"])],
        ["High risk", str(summary["high"])],
        ["Medium risk", str(summary["medium"])],
        ["Low risk", str(summary["low"])],
        ["Claims by type", type_lines],
        ["Review status", status_lines],
        ["With a verdict recorded", str(summary["with_verdict"])],
        ["Still without a verdict", str(summary["without_verdict"])],
        ["How to use", "Work the Claims sheet top-down or filter Risk = High first. "
                       "For each claim open the suggested kind of primary source, "
                       "then set Status, Verdict, Evidence URL and Evidence date."],
        ["Verdict options", " / ".join(VERDICT_OPTIONS)],
        ["Honest boundary", BOUNDARY],
    ]
    summary_sheet = Sheet(
        name="Summary",
        headers=["Metric", "Value"],
        rows=summary_rows,
        widths=[30, 110],
        wrap_columns={1},
        label_value=True,
    )

    rules_sheet = Sheet(
        name="Rules",
        headers=["Signal", "Points", "Risk on its own", "Suggested source to check"],
        rows=RULE_ROWS + [
            ["—", "—", "—", "Points add up (cap 100). High >= 25, Medium >= 10, Low < 10. "
                              "*Medium signals become High when combined with any other signal."],
        ],
        widths=[58, 10, 18, 72],
        wrap_columns={0, 3},
    )
    return [claims_sheet, summary_sheet, rules_sheet]


def claims_csv(claims: list[Claim]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CLAIM_HEADERS)
    for claim in claims:
        writer.writerow(_claim_row(claim))
    return buffer.getvalue()


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def markdown_report(
    claims: list[Claim],
    *,
    title: str,
    input_name: str,
    generated_on: str,
    duplicates_removed: int = 0,
) -> str:
    summary = summarise(claims, duplicates_removed)
    lines = [
        f"# Fact-check report — {title}",
        "",
        f"- Input: `{input_name}`",
        f"- Generated: {generated_on}",
        f"- Claims: **{summary['total']}** "
        f"(High {summary['high']} · Medium {summary['medium']} · Low {summary['low']}; "
        f"{summary['duplicates_removed']} duplicate(s) removed)",
        "",
        f"> {BOUNDARY}",
        "",
        "## Review queue (highest risk first)",
        "",
        "| ID | Risk | Score | Claim | Type | Verdict |",
        "|---|---|---:|---|---|---|",
    ]
    for claim in prioritised(claims):
        lines.append(
            f"| {claim.claim_id} | {claim.risk} | {claim.risk_score} | "
            f"{_md_escape(claim.text)} | {_md_escape('; '.join(claim.types))} | "
            f"{_md_escape(claim.verdict) or '—'} |"
        )
    if not claims:
        lines.append("| — | — | — | No checkable claims were extracted. "
                     "Check the input, or list claims manually. | — | — |")

    lines += ["", "## Claim-by-claim worksheet", ""]
    for claim in prioritised(claims):
        lines += [
            f"### {claim.claim_id} · {claim.risk} risk (score {claim.risk_score})",
            "",
            f"> {_md_escape(claim.text)}",
            "",
            f"- **Type:** {'; '.join(claim.types)}",
            f"- **Why flagged:** {'; '.join(claim.reasons)}",
            f"- **Check against:** {'; '.join(claim.suggested_sources)}",
            f"- **Found at:** {claim.source_location or '—'}",
            f"- **Status:** {claim.status or 'Not checked'}",
            f"- **Verdict:** {claim.verdict or '_(fill in: ' + ' / '.join(VERDICT_OPTIONS) + ')_'}",
            f"- **Evidence URL:** {claim.evidence_url or '_(paste the primary source link)_'}",
            f"- **Evidence date:** {claim.evidence_date or '_(date of the source / date checked)_'}",
            f"- **Reviewer / notes:** {claim.reviewer or '—'}"
            + (f" — {claim.notes}" if claim.notes else ""),
            "",
        ]

    lines += [
        "## Sign-off",
        "",
        "- [ ] Every High-risk claim has a verdict and an evidence link, or was removed/softened.",
        "- [ ] Every percentage still shows its denominator and date in the published text.",
        "- [ ] Absolute/superlative wording is either proven or rewritten.",
        "- [ ] Prices, dates and rankings were checked against sources dated close to publication.",
        "- Reviewer: __________  Date: __________",
        "",
    ]
    return "\n".join(lines)
