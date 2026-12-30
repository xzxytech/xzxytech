"""A small styled .xlsx writer built only on the standard library.

An .xlsx file is a zip of XML parts. Writing those parts directly keeps
this tool dependency-free (no openpyxl to install on a client's machine)
while still producing a workbook a human can work in: navy headers,
banded rows, frozen panes, auto-filters, real numeric cells for money
(so Excel can sum them), and print setup. Cells are inline strings or
numbers; no shared-strings table is needed at this scale.
"""

from __future__ import annotations

import zipfile
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

# Style indexes into <cellXfs> below.
HEADER, PLAIN, BANDED, MONEY, MONEY_BANDED, PERCENT = range(6)
LABEL, VALUE, WRAP, WRAP_BANDED = 6, 7, 8, 9
GOOD, WARN, BAD = 10, 11, 12

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2">
<numFmt numFmtId="164" formatCode="#,##0.00"/>
<numFmt numFmtId="165" formatCode="0.00%"/>
</numFmts>
<fonts count="3">
<font><sz val="11"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FF1F3864"/><name val="Calibri"/></font>
</fonts>
<fills count="8">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF1F3864"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFD9E2F3"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFC6EFCE"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFEB9C"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFC7CE"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFF2F2F2"/></patternFill></fill>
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
<cellXfs count="13">
<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="center"/></xf>
<xf numFmtId="0" fontId="0" fillId="7" borderId="1" xfId="0" applyFill="1" applyBorder="1"><alignment vertical="center"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"><alignment vertical="center"/></xf>
<xf numFmtId="164" fontId="0" fillId="7" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1"><alignment vertical="center"/></xf>
<xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"><alignment vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="7" borderId="1" xfId="0" applyFill="1" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="2" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center"/></xf>
</cellXfs>
</styleSheet>"""

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

_STATUS_STYLE = {
    "matched": GOOD, "matched_with_refund": GOOD,
    "matched_net_of_fees": GOOD, "matched_net_of_fees_and_refund": GOOD,
    "partial_payment": WARN, "overpaid": WARN, "amount_mismatch": WARN,
    "currency_mismatch": BAD, "unmatched": BAD, "cancelled": WARN,
    "duplicate": WARN, "suggested_match_needs_review": WARN,
    "invalid_row": BAD,
}
_WRAP_HEADERS = {"note", "reason", "reasons", "detail", "raw_row"}


def _column_letter(index: int) -> str:
    letters, index = "", index + 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float, Decimal)) \
        and not isinstance(value, bool)


def _cell(row: int, col: int, value: object, style: int) -> str:
    ref = f"{_column_letter(col)}{row}"
    if value is None or value == "":
        return f'<c r="{ref}" s="{style}"/>'
    if _is_number(value):
        return f'<c r="{ref}" s="{style}"><v>{Decimal(str(value))}</v></c>'
    text = escape(str(value))
    return (f'<c r="{ref}" s="{style}" t="inlineStr">'
            f'<is><t xml:space="preserve">{text}</t></is></c>')


def _sheet_xml(name: str, headers: list[str],
               rows: list[list[object]]) -> str:
    is_summary = name.casefold() == "summary"
    widths = []
    for i, header in enumerate(headers):
        if is_summary:
            widths.append(46 if i == 0 else 30)
            continue
        longest = max([len(str(header))] +
                      [len(str(r[i])) if i < len(r) else 0 for r in rows])
        cap = 64 if header in _WRAP_HEADERS else 30
        widths.append(min(max(longest + 2, 12), cap))
    cols = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(widths))
    status_col = headers.index("status") if "status" in headers else -1

    body = ['<row r="1" ht="32" customHeight="1">' + "".join(
        _cell(1, i, h, HEADER) for i, h in enumerate(headers)) + "</row>"]
    for r, row in enumerate(rows):
        row_idx, banded = r + 2, r % 2 == 1
        cells = []
        for c, value in enumerate(row):
            if c == status_col and str(value) in _STATUS_STYLE:
                style = _STATUS_STYLE[str(value)]
            elif is_summary and c == 0:
                style = LABEL
            elif is_summary:
                style = VALUE
            elif _is_number(value) and isinstance(value, Decimal):
                style = MONEY_BANDED if banded else MONEY
            elif headers[c] in _WRAP_HEADERS:
                style = WRAP_BANDED if banded else WRAP
            else:
                style = BANDED if banded else PLAIN
            cells.append(_cell(row_idx, c, value, style))
        body.append(f'<row r="{row_idx}">{"".join(cells)}</row>')

    last_col = _column_letter(len(headers) - 1) if headers else "A"
    filter_xml = "" if is_summary or not rows else \
        f'<autoFilter ref="A1:{last_col}{len(rows) + 1}"/>'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<worksheet xmlns="{_MAIN_NS}">'
        '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
        f"<cols>{cols}</cols>"
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
        'state="frozen"/>'
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>'
        "</sheetView></sheetViews>"
        f"<sheetData>{''.join(body)}</sheetData>{filter_xml}"
        '<pageSetup orientation="landscape" fitToWidth="1" '
        'fitToHeight="0"/><printOptions horizontalCentered="1"/>'
        "</worksheet>")


def write_workbook(dest: str | Path,
                   sheets: list[tuple[str, list[str],
                                      list[list[object]]]]) -> None:
    """Write ``[(sheet_name, headers, rows), ...]`` as a real .xlsx."""
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(len(sheets)))
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
        'content-types">'
        '<Default Extension="rels" ContentType="application/vnd.'
        'openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        f"{overrides}</Types>")
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{_PKG_REL_NS}">'
        f'<Relationship Id="rId1" Type="{_REL_NS}/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>')
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{_PKG_REL_NS}">'
        + "".join(
            f'<Relationship Id="rId{i + 1}" Type="{_REL_NS}/worksheet" '
            f'Target="worksheets/sheet{i + 1}.xml"/>'
            for i in range(len(sheets)))
        + f'<Relationship Id="rIdStyles" Type="{_REL_NS}/styles" '
          'Target="styles.xml"/></Relationships>')
    sheet_tags = "".join(
        f'<sheet name="{escape(name[:31])}" sheetId="{i + 1}" '
        f'r:id="rId{i + 1}"/>'
        for i, (name, _, _) in enumerate(sheets))
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<workbook xmlns="{_MAIN_NS}" xmlns:r="{_REL_NS}">'
        f"<sheets>{sheet_tags}</sheets></workbook>")

    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/styles.xml", _STYLES)
        for i, (name, headers, rows) in enumerate(sheets):
            archive.writestr(f"xl/worksheets/sheet{i + 1}.xml",
                             _sheet_xml(name, headers, rows))
