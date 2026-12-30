"""Minimal styled .xlsx writer using only the standard library.

Writes a real Office Open XML workbook — navy header rows, banded rows,
colour-coded risk cells, wrapped claim text, frozen panes, auto-filter,
print setup and Excel data-validation dropdowns — so the tool needs
zero third-party dependencies and still hands over a workbook a
reviewer can fill in directly.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape


@dataclass
class Sheet:
    name: str
    headers: list[str]
    rows: list[list[str]] = field(default_factory=list)
    widths: list[int] = field(default_factory=list)  # per column; auto if empty
    wrap_columns: set[int] = field(default_factory=set)
    # column index -> {cell value: style key} for colour coding
    colour_columns: dict[int, dict[str, str]] = field(default_factory=dict)
    # column index -> dropdown options (data validation, rows 2..last+20)
    dropdowns: dict[int, list[str]] = field(default_factory=dict)
    label_value: bool = False  # Summary style: bold first column, no filter


# Style indexes into the cellXfs table below.
_STYLE = {
    "plain": 0,
    "header": 1,
    "banded": 2,
    "high": 3,
    "medium": 4,
    "low": 5,
    "label": 6,
    "value": 7,
    "wrap": 8,
    "wrap_banded": 9,
    "centre": 10,
    "centre_banded": 11,
}

_STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="3">
<font><sz val="11"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FF1F3864"/><name val="Calibri"/></font>
</fonts>
<fills count="7">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF1F3864"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFD9E2F3"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFC7CE"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFEB9C"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFC6EFCE"/></patternFill></fill>
</fills>
<borders count="2">
<border/>
<border>
<left style="thin"><color rgb="FFB4C6E7"/></left>
<right style="thin"><color rgb="FFB4C6E7"/></right>
<top style="thin"><color rgb="FFB4C6E7"/></top>
<bottom style="thin"><color rgb="FFB4C6E7"/></bottom>
</border>
</borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
<cellXfs count="12">
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="center"/></xf>
<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1"><alignment vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
</cellXfs>
</styleSheet>"""


def _col_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _cell(row: int, col: int, value: str, style_key: str) -> str:
    ref = f"{_col_letter(col)}{row}"
    text = escape(str(value))
    return (
        f'<c r="{ref}" s="{_STYLE[style_key]}" t="inlineStr">'
        f'<is><t xml:space="preserve">{text}</t></is></c>'
    )


def _sheet_xml(sheet: Sheet) -> str:
    widths = sheet.widths or [
        min(max(len(h) + 2, 13), 34) for h in sheet.headers
    ]
    cols = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(widths)
    )
    body = [
        '<row r="1" ht="32" customHeight="1">'
        + "".join(_cell(1, i, h, "header") for i, h in enumerate(sheet.headers))
        + "</row>"
    ]
    for r, row in enumerate(sheet.rows):
        row_idx = r + 2
        banded = r % 2 == 1
        cells = []
        for c, value in enumerate(row):
            colour = sheet.colour_columns.get(c, {}).get(value)
            if colour:
                style = colour
            elif sheet.label_value and c == 0:
                style = "label"
            elif sheet.label_value:
                style = "value"
            elif c in sheet.wrap_columns:
                style = "wrap_banded" if banded else "wrap"
            elif len(str(value)) <= 12:
                style = "centre_banded" if banded else "centre"
            else:
                style = "banded" if banded else "plain"
            cells.append(_cell(row_idx, c, value, style))
        # Taller rows when wrapped text needs several lines at its
        # column width, so nothing is clipped in Excel/LibreOffice.
        lines_needed = 1
        for c in sheet.wrap_columns:
            if c < len(row) and c < len(widths):
                chars_per_line = max(int(widths[c] * 1.02), 8)
                est = -(-len(str(row[c])) // chars_per_line)
                lines_needed = max(lines_needed, est)
        height = ""
        if lines_needed > 1:
            height = f' ht="{min(6 + 13.5 * lines_needed, 135)}" customHeight="1"'
        body.append(f'<row r="{row_idx}"{height}>{"".join(cells)}</row>')

    validations = ""
    if sheet.dropdowns:
        last = len(sheet.rows) + 21  # room for claims added by hand
        entries = []
        for col, options in sorted(sheet.dropdowns.items()):
            letter = _col_letter(col)
            formula = escape('"' + ",".join(options) + '"')
            entries.append(
                '<dataValidation type="list" allowBlank="1" showDropDown="0" '
                'showErrorMessage="1" errorTitle="Pick from the list" '
                'error="Please choose one of the listed values so the summary stays countable." '
                f'sqref="{letter}2:{letter}{last}">'
                f"<formula1>{formula}</formula1></dataValidation>"
            )
        validations = f'<dataValidations count="{len(entries)}">{"".join(entries)}</dataValidations>'

    last_col = _col_letter(len(sheet.headers) - 1) if sheet.headers else "A"
    auto_filter = "" if sheet.label_value else (
        f'<autoFilter ref="A1:{last_col}{max(len(sheet.rows) + 1, 1)}"/>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
        f"<cols>{cols}</cols>"
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>'
        "</sheetView></sheetViews>"
        f"<sheetData>{''.join(body)}</sheetData>"
        f"{auto_filter}{validations}"
        '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
        '<printOptions horizontalCentered="1"/>'
        "</worksheet>"
    )


def write_xlsx(dest: str | Path, sheets: list[Sheet]) -> None:
    """Write ``sheets`` to ``dest`` as a styled .xlsx workbook."""
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'spreadsheetml.worksheet+xml"/>'
        for i in range(len(sheets))
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        f"{overrides}</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(
            f'<Relationship Id="rId{i + 1}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            f'relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
            for i in range(len(sheets))
        )
        + '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<sheets>"
        + "".join(
            f'<sheet name="{escape(s.name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
            for i, s in enumerate(sheets)
        )
        + "</sheets></workbook>"
    )
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/styles.xml", _STYLES_XML)
        for i, sheet in enumerate(sheets):
            archive.writestr(f"xl/worksheets/sheet{i + 1}.xml", _sheet_xml(sheet))
