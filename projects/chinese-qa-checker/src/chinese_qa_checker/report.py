"""Report writers: CSV, Markdown, and a styled Excel (.xlsx) issue list.

The xlsx writer uses only the standard library (zipfile + XML) so the
tool has zero dependencies. The workbook has two sheets:
  - Summary: run statistics, severity and issue-type breakdown
  - Issues:  one row per issue, severity colour band, filters, frozen header
"""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from .checker import Issue, Segment, summarize

_COLUMNS = ["id", "type", "severity", "source_en", "target_zh", "detail", "suggestion"]
_HEADERS = ["Segment ID", "Issue Type", "Severity", "Source (EN)",
            "Target (ZH)", "Detail", "Suggested Fix"]


def write_csv(issues: list[Issue], path: str | Path) -> Path:
    p = Path(path)
    with p.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=_COLUMNS)
        writer.writeheader()
        for issue in issues:
            writer.writerow(issue.as_row())
    return p


def render_markdown(segments: list[Segment], issues: list[Issue],
                    source_name: str = "") -> str:
    s = summarize(segments, issues)
    lines = [
        "# Chinese Localization QA Report",
        "",
        f"- Input: `{source_name}`" if source_name else "- Input: (in memory)",
        f"- Segments checked: **{s['segments_checked']}**",
        f"- Segments with issues: **{s['segments_with_issues']}** "
        f"(clean: {s['segments_clean']})",
        f"- Total issues: **{s['total_issues']}** "
        f"(critical {s['by_severity']['critical']} · "
        f"major {s['by_severity']['major']} · minor {s['by_severity']['minor']})",
        "",
        "> Automated pre-check only. Every flag is a candidate for a human "
        "native reviewer; meaning, tone and fluency still need human review.",
        "",
    ]
    if s["by_type"]:
        lines += ["## Issues by type", "", "| Type | Count |", "|---|---:|"]
        lines += [f"| `{t}` | {c} |" for t, c in s["by_type"].items()]
        lines.append("")
    if not issues:
        lines += ["## Result", "", "No issues found by the automated checks. "
                  "Human native review is still recommended.", ""]
        return "\n".join(lines)
    lines += ["## Issue list", "",
              "| ID | Type | Severity | Source (EN) | Target (ZH) | Detail | Suggested fix |",
              "|---|---|---|---|---|---|---|"]
    for i in issues:
        def cell(v: str) -> str:
            return v.replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {cell(i.id)} | `{i.type}` | {i.severity} | {cell(i.source)} "
            f"| {cell(i.target)} | {cell(i.detail)} | {cell(i.suggestion)} |")
    lines.append("")
    return "\n".join(lines)


def write_markdown(segments: list[Segment], issues: list[Issue],
                   path: str | Path, source_name: str = "") -> Path:
    p = Path(path)
    p.write_text(render_markdown(segments, issues, source_name), encoding="utf-8")
    return p


# ------------------------------------------------------------- xlsx writer
# Style indices (see _STYLES_XML): fonts / fills / borders / cellXfs combos.
_XF_TITLE, _XF_SUBTITLE, _XF_HEADER = 1, 2, 3
_XF_LABEL, _XF_VALUE, _XF_CELL, _XF_WRAP = 4, 5, 6, 7
_XF_SEV = {"critical": 8, "major": 9, "minor": 10}
_XF_BAND = 11  # light grey banding for alternating issue rows

_STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="5">
<font><sz val="11"/><name val="Calibri"/></font>
<font><b/><sz val="16"/><color rgb="FF1F3864"/><name val="Calibri"/></font>
<font><i/><sz val="10"/><color rgb="FF595959"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><name val="Calibri"/></font>
</fonts>
<fills count="7">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF1F3864"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFF8CBAD"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFE699"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFDDEBF7"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFF2F2F2"/></patternFill></fill>
</fills>
<borders count="2">
<border/>
<border><left style="thin"><color rgb="FFBFBFBF"/></left>
<right style="thin"><color rgb="FFBFBFBF"/></right>
<top style="thin"><color rgb="FFBFBFBF"/></top>
<bottom style="thin"><color rgb="FFBFBFBF"/></bottom></border>
</borders>
<cellXfs count="12">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" applyFont="1"/>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" applyFont="1"/>
<xf numFmtId="0" fontId="3" fillId="2" borderId="1" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="4" fillId="0" borderId="0" applyFont="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" applyBorder="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="4" fillId="3" borderId="1" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="0" fontId="4" fillId="4" borderId="1" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="0" fontId="0" fillId="5" borderId="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="0" fontId="0" fillId="6" borderId="1" applyFill="1" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
</cellXfs>
</styleSheet>"""


def _col_letter(n: int) -> str:
    letters = ""
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _sheet_xml(rows: list[list[tuple[str, int]]], widths: list[float],
               freeze_row: int = 0, autofilter: str = "",
               row_heights: dict[int, float] | None = None) -> str:
    cols = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(widths))
    pane = (f'<pane ySplit="{freeze_row}" topLeftCell="A{freeze_row + 1}" '
            f'activePane="bottomLeft" state="frozen"/>') if freeze_row else ""
    out_rows = []
    for r, row in enumerate(rows, start=1):
        height = (row_heights or {}).get(r)
        attrs = f' ht="{height}" customHeight="1"' if height else ""
        cells = []
        for c, (value, xf) in enumerate(row, start=1):
            ref = f"{_col_letter(c)}{r}"
            if isinstance(value, (int, float)):
                cells.append(f'<c r="{ref}" s="{xf}"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{ref}" s="{xf}" t="inlineStr">'
                             f'<is><t xml:space="preserve">{escape(str(value))}</t></is></c>')
        out_rows.append(f'<row r="{r}"{attrs}>' + "".join(cells) + "</row>")
    filt = f'<autoFilter ref="{autofilter}"/>' if autofilter else ""
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
            f'<sheetViews><sheetView workbookViewId="0">{pane}</sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>' + "".join(out_rows) +
            f'</sheetData>{filt}'
            '<pageSetup orientation="landscape" paperSize="9" '
            'fitToWidth="1" fitToHeight="0"/></worksheet>')


def write_xlsx(segments: list[Segment], issues: list[Issue],
               path: str | Path, source_name: str = "") -> Path:
    s = summarize(segments, issues)

    summary_rows: list[list[tuple]] = [
        [("Chinese Localization QA Report", _XF_TITLE)],
        [("Automated pre-check — flags are candidates for human native review, "
          "not a substitute for it.", _XF_SUBTITLE)],
        [],
        [("Input file", _XF_LABEL), (source_name or "(in memory)", _XF_VALUE)],
        [("Segments checked", _XF_LABEL), (s["segments_checked"], _XF_VALUE)],
        [("Segments with issues", _XF_LABEL), (s["segments_with_issues"], _XF_VALUE)],
        [("Clean segments", _XF_LABEL), (s["segments_clean"], _XF_VALUE)],
        [("Total issues", _XF_LABEL), (s["total_issues"], _XF_VALUE)],
        [],
        [("Severity", _XF_HEADER), ("Count", _XF_HEADER), ("Meaning", _XF_HEADER)],
        [("critical", _XF_SEV["critical"]), (s["by_severity"]["critical"], _XF_CELL),
         ("Wrong/missing data, broken placeholder, empty translation", _XF_WRAP)],
        [("major", _XF_SEV["major"]), (s["by_severity"]["major"], _XF_CELL),
         ("Terminology, Traditional characters, inconsistency, untranslated", _XF_WRAP)],
        [("minor", _XF_SEV["minor"]), (s["by_severity"]["minor"], _XF_CELL),
         ("Punctuation, spacing, length anomalies", _XF_WRAP)],
        [],
        [("Issue type", _XF_HEADER), ("Count", _XF_HEADER)],
    ]
    summary_rows += [[(t, _XF_CELL), (c, _XF_CELL)] for t, c in s["by_type"].items()]
    if not s["by_type"]:
        summary_rows.append([("No issues found", _XF_CELL), (0, _XF_CELL)])

    issue_rows: list[list[tuple]] = [[(h, _XF_HEADER) for h in _HEADERS]]
    for idx, issue in enumerate(issues):
        row = issue.as_row()
        band = _XF_BAND if idx % 2 else _XF_WRAP
        issue_rows.append([
            (row["id"], band), (row["type"], band),
            (row["severity"], _XF_SEV[issue.severity]),
            (row["source_en"], band), (row["target_zh"], band),
            (row["detail"], band), (row["suggestion"], band),
        ])
    if not issues:
        issue_rows.append([("—", _XF_CELL), ("No issues found", _XF_WRAP)])

    sheets = [
        ("Summary", _sheet_xml(summary_rows, [28, 14, 62],
                               row_heights={1: 24, 10: 20, 15: 20})),
        ("Issues", _sheet_xml(issue_rows, [14, 28, 12, 42, 42, 48, 48],
                              freeze_row=1,
                              autofilter=f"A1:G{max(len(issue_rows), 1)}",
                              row_heights={1: 28})),
    ]
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets>' + "".join(
                    f'<sheet name="{name}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
                    for i, (name, _) in enumerate(sheets)) + '</sheets></workbook>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i + 1}" '
                      'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                      f'Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
            + f'<Relationship Id="rId{len(sheets) + 1}" '
              'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
              'Target="styles.xml"/></Relationships>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     + "".join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
                               'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                               for i in range(len(sheets)))
                     + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" '
                 'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                 'Target="xl/workbook.xml"/></Relationships>')

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/styles.xml", _STYLES_XML)
        for i, (_, xml) in enumerate(sheets):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", xml)
    p = Path(path)
    p.write_bytes(buffer.getvalue())
    return p
