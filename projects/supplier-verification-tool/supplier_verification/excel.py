"""Professional Excel workbook writer (openpyxl) with a CSV fallback.

Sheets: Cover, Comparison, Three-Name Check, Risk Register,
Open Questions, Input Data, Scoring Rules. Print-ready: landscape fit,
frozen panes, filters, wrapped text, band colour fills.
"""
from __future__ import annotations

import csv
from pathlib import Path

from .core import BANDS, SCORING_RULES, recommendation
from .report import BOUNDARY, _fmt, _match_label, _synthetic_banner

NAVY = "1F3864"
GREY = "F1F3F4"
BAND_FILL = {"Green": "C6EFCE", "Yellow": "FFEB9C", "Red": "FFC7CE"}
BAND_FONT = {"Green": "006100", "Yellow": "9C5700", "Red": "9C0006"}


def write_excel(meta, assessments, out_path, generated=None):
    """Write .xlsx if openpyxl is available, else a comparison .csv.
    Returns the actual path written."""
    out_path = Path(out_path)
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        csv_path = out_path.with_suffix(".csv")
        _write_csv(assessments, csv_path)
        return csv_path
    _write_xlsx(meta, assessments, out_path, generated)
    return out_path


def _write_csv(assessments, path):
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["supplier", "score", "band", "quote_cny", "moq",
                         "sample_price_cny", "lead_time_days", "founded_year"])
        for a in assessments:
            s = a.supplier
            writer.writerow([s.company_name, a.score, a.band, s.quote_cny, s.moq,
                             s.sample_price_cny, s.lead_time_days, s.founded_year])


def _write_xlsx(meta, assessments, out_path, generated):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    title_font = Font(name="Calibri", size=16, bold=True, color=NAVY)
    head_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=NAVY)
    wrap = Alignment(wrap_text=True, vertical="top")
    ranked = sorted(assessments, key=lambda a: -a.score)
    rec = recommendation(assessments)

    def setup(ws, widths, landscape=True):
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = "landscape" if landscape else "portrait"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.print_title_rows = "1:2"
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def header(ws, row, values):
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.fill, cell.alignment = head_font, head_fill, wrap
        ws.row_dimensions[row].height = 30

    def band_cell(cell, band):
        cell.fill = PatternFill("solid", fgColor=BAND_FILL[band])
        cell.font = Font(name="Calibri", bold=True, color=BAND_FONT[band])
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # --- Cover -------------------------------------------------------------
    ws = wb.active
    ws.title = "Cover"
    setup(ws, [28, 95], landscape=False)
    ws["A1"] = "China Supplier Verification Report"
    ws["A1"].font = title_font
    rows = [
        ("Product", meta.get("product", "—")),
        ("Target quantity", meta.get("quantity", "—")),
        ("Buyer market", meta.get("buyer_country", "—")),
        ("Required certifications", ", ".join(meta.get("required_certifications", [])) or "—"),
        ("Suppliers compared", len(assessments)),
        ("Generated", generated or "—"),
        ("Recommendation",
         f"{rec.supplier.company_name} ({rec.band}, {rec.score}/100) — start sampling "
         "after closing its open questions." if rec else
         "None — no supplier clears the Red band. Do not pay yet."),
        ("How to read this file",
         "Comparison = side-by-side terms and scores. Three-Name Check = licence vs shop "
         "vs payee. Risk Register = every deduction and its reason. Open Questions = "
         "what to ask each supplier before payment. Scoring Rules = the full published rules."),
        ("Scope & limits", BOUNDARY),
    ]
    banner = _synthetic_banner(meta)
    if banner:
        rows.insert(0, ("⚠ Synthetic example", banner))
    for i, (label, value) in enumerate(rows, 3):
        a, b = ws.cell(row=i, column=1, value=label), ws.cell(row=i, column=2, value=value)
        a.font = Font(name="Calibri", bold=True, color=NAVY)
        a.alignment = b.alignment = wrap
        ws.row_dimensions[i].height = 45 if len(str(value)) > 110 else 18

    # --- Comparison ----------------------------------------------------------
    ws = wb.create_sheet("Comparison")
    setup(ws, [34, 9, 10, 12, 11, 9, 12, 10, 10, 15, 11, 30])
    ws.merge_cells("A1:L1")
    ws["A1"] = f"Supplier comparison — {meta.get('product', '')}"
    ws["A1"].font = title_font
    header(ws, 2, ["Supplier", "Score", "Band", "Quote (CNY)", "vs median", "MOQ",
                   "Sample (CNY)", "Lead (days)", "Founded", "Capital (CNY)",
                   "Type", "Top risk / note"])
    for r, a in enumerate(ranked, 3):
        s = a.supplier
        top = next((f.reason for f in a.findings if f.deduction), "No deductions.")
        values = [s.company_name, a.score, a.band, s.quote_cny,
                  (f"{a.quote_deviation_pct:+.0f}%" if a.quote_deviation_pct is not None else "—"),
                  s.moq, s.sample_price_cny, s.lead_time_days, s.founded_year,
                  s.registered_capital_cny, s.entity_type or "—", top]
        for c, value in enumerate(values, 1):
            cell = ws.cell(row=r, column=c, value=value)
            cell.alignment = wrap
            if c in (4, 7, 10) and isinstance(value, (int, float)):
                cell.number_format = '#,##0.00'
        band_cell(ws.cell(row=r, column=3), a.band)
        ws.row_dimensions[r].height = 42
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:L{2 + len(ranked)}"
    note_row = 4 + len(ranked)
    ws.merge_cells(f"A{note_row}:L{note_row}")
    ws.cell(row=note_row, column=1,
            value="Bands: " + " · ".join(f"{label} ≥{floor}: {desc}" for floor, label, desc in BANDS)
            ).alignment = wrap

    # --- Three-name check ------------------------------------------------------
    ws = wb.create_sheet("Three-Name Check")
    setup(ws, [34, 36, 36, 36, 16, 16])
    ws.merge_cells("A1:F1")
    ws["A1"] = "Three-name consistency: licence vs shop vs payee"
    ws["A1"].font = title_font
    header(ws, 2, ["Supplier", "Business-licence name", "Shop name (1688/Alibaba)",
                   "Payee / beneficiary name", "Shop = licence?", "Payee = licence?"])
    for r, a in enumerate(ranked, 3):
        s = a.supplier
        for c, value in enumerate([s.company_name, s.license_name or "—",
                                   s.shop_name or "—", s.payee_name or "—"], 1):
            ws.cell(row=r, column=c, value=value).alignment = wrap
        for c, key in ((5, "shop_matches_license"), (6, "payee_matches_license")):
            cell = ws.cell(row=r, column=c, value=_match_label(a.three_name[key]))
            cell.alignment = Alignment(horizontal="center")
            if a.three_name[key] is False:
                band_cell(cell, "Red" if c == 6 else "Yellow")
            elif a.three_name[key] is True:
                band_cell(cell, "Green")
        ws.row_dimensions[r].height = 36
    ws.freeze_panes = "A3"

    # --- Risk register -----------------------------------------------------------
    ws = wb.create_sheet("Risk Register")
    setup(ws, [34, 30, 10, 11, 78])
    ws.merge_cells("A1:E1")
    ws["A1"] = "Risk register — every deduction, with its reason"
    ws["A1"].font = title_font
    header(ws, 2, ["Supplier", "Rule", "Points", "Severity", "Reason"])
    r = 3
    for a in ranked:
        for f in a.findings:
            for c, value in enumerate([a.supplier.company_name, f.rule,
                                       -f.deduction if f.deduction else 0,
                                       f.severity, f.reason], 1):
                ws.cell(row=r, column=c, value=value).alignment = wrap
            ws.row_dimensions[r].height = 36
            r += 1
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:E{r - 1}"

    # --- Open questions ------------------------------------------------------------
    ws = wb.create_sheet("Open Questions")
    setup(ws, [34, 8, 100])
    ws.merge_cells("A1:C1")
    ws["A1"] = "Open questions to close before payment"
    ws["A1"].font = title_font
    header(ws, 2, ["Supplier", "#", "Question"])
    r = 3
    for a in ranked:
        for i, q in enumerate(a.open_questions or
                              ["Sight original licence/certificate copies and confirm bank beneficiary."], 1):
            for c, value in enumerate([a.supplier.company_name, i, q], 1):
                ws.cell(row=r, column=c, value=value).alignment = wrap
            ws.row_dimensions[r].height = 36
            r += 1
    ws.freeze_panes = "A3"

    # --- Input data (audit trail) ----------------------------------------------------
    ws = wb.create_sheet("Input Data")
    fields = ["company_name", "license_name", "shop_name", "payee_name", "founded_year",
              "registered_capital_cny", "business_scope", "registration_status",
              "entity_type", "claimed_type", "quote_cny", "moq", "sample_price_cny",
              "lead_time_days", "certifications", "contact_email", "payment_terms",
              "platform_years", "platform_rating", "sources", "verified_fields", "notes"]
    setup(ws, [26] * len(fields))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(fields))
    ws["A1"] = "Input data exactly as recorded (audit trail)"
    ws["A1"].font = title_font
    header(ws, 2, fields)
    for r, a in enumerate(ranked, 3):
        for c, field_name in enumerate(fields, 1):
            ws.cell(row=r, column=c, value=_fmt(getattr(a.supplier, field_name))).alignment = wrap
    ws.freeze_panes = "B3"

    # --- Scoring rules -----------------------------------------------------------------
    ws = wb.create_sheet("Scoring Rules")
    setup(ws, [36, 10, 90])
    ws.merge_cells("A1:C1")
    ws["A1"] = "Published scoring rules (start at 100; Green ≥75, Yellow 50–74, Red <50)"
    ws["A1"].font = title_font
    header(ws, 2, ["Rule", "Points", "Meaning"])
    for r, (rule, pts, desc) in enumerate(SCORING_RULES, 3):
        for c, value in enumerate([rule, -pts, desc], 1):
            ws.cell(row=r, column=c, value=value).alignment = wrap
    ws.freeze_panes = "A3"

    wb.save(out_path)
