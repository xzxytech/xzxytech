"""CSV loading with tolerant column aliases and configurable mapping.

Real exports never agree on headers: Shopify says ``Name`` / ``Total``,
a payment gateway says ``Order reference`` / ``Net amount``, a bank says
``Reference`` / ``Credit``. This module normalises headers, matches them
against known aliases, and lets the user override any field explicitly
through a JSON mapping file. Money is parsed as :class:`~decimal.Decimal`
so totals never drift by floating-point dust.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

# Canonical field -> header aliases (already in normalised form).
ALIASES: dict[str, tuple[str, ...]] = {
    "order_id": (
        "order_id", "orderid", "order_no", "order_number", "order_num",
        "order_reference", "order_ref", "order", "name", "reference",
        "ref", "related_order", "merchant_order_id", "external_id",
    ),
    "payment_id": (
        "payment_id", "transaction_id", "txn_id", "charge_id",
        "payout_id", "settlement_id", "payment_reference", "id",
    ),
    "amount": (
        "amount", "total", "order_total", "grand_total", "gross",
        "gross_amount", "net", "net_amount", "settled_amount",
        "settlement_amount", "payout_amount", "credit", "value",
        "price", "paid_amount", "amount_paid", "received_amount",
    ),
    "date": (
        "date", "order_date", "created_at", "created", "transaction_date",
        "settlement_date", "paid_at", "payment_date", "processed_at",
        "value_date",
    ),
    "fee": ("fee", "fees", "commission", "processing_fee", "platform_fee",
            "gateway_fee", "service_fee"),
    "refund": ("refund", "refund_amount", "refunded", "refunded_amount",
               "chargeback_amount"),
    "currency": ("currency", "currency_code", "ccy"),
    "channel": ("channel", "source", "platform", "store", "sales_channel"),
    "status": ("status", "payment_status", "order_status", "state"),
    "type": ("type", "transaction_type", "kind", "entry_type"),
    "customer": ("customer", "customer_name", "buyer", "email",
                 "customer_email", "name_of_customer"),
}

REQUIRED = ("order_id", "amount")
OPTIONAL = tuple(k for k in ALIASES if k not in REQUIRED)


def normalise_header(header: str) -> str:
    """``Order ID`` / ``order-id`` / ``ORDER_ID`` all become ``order_id``."""
    text = header.strip().lstrip("\ufeff").lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def normalise_order_id(raw: str) -> str:
    """Matching key for an order id: trimmed, ``#`` dropped, case-folded."""
    return raw.strip().lstrip("#").strip().casefold()


@dataclass
class Record:
    """One parsed order or payment row."""

    order_id: str                      # as written in the file
    amount: Decimal
    row_number: int                    # 1-based data row (header excluded)
    date: date | None = None
    date_raw: str = ""
    fee: Decimal = Decimal("0")
    refund: Decimal = Decimal("0")
    currency: str = ""
    channel: str = ""
    status: str = ""
    type: str = ""
    customer: str = ""
    payment_id: str = ""
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return normalise_order_id(self.order_id)


@dataclass
class RowError:
    source: str        # "orders" | "payments"
    row_number: int
    reason: str
    raw: str


class ColumnMappingError(ValueError):
    """Raised when a required column cannot be found or mapped."""


def resolve_columns(headers: list[str],
                    overrides: dict[str, str] | None = None,
                    *, source: str = "csv") -> dict[str, str]:
    """Map canonical field -> actual header present in the file.

    Explicit ``overrides`` (canonical -> header as written by the user)
    win over aliases. Raises :class:`ColumnMappingError` listing what was
    found when a required field has no match, so the fix is obvious.
    """
    overrides = overrides or {}
    by_norm: dict[str, str] = {}
    for header in headers:
        by_norm.setdefault(normalise_header(header), header)

    mapping: dict[str, str] = {}
    used: set[str] = set()
    # Overrides first so they can claim a header an alias would grab.
    for canonical, wanted in overrides.items():
        if canonical not in ALIASES:
            raise ColumnMappingError(
                f"{source}: unknown field {canonical!r} in mapping; "
                f"valid fields: {', '.join(sorted(ALIASES))}")
        actual = by_norm.get(normalise_header(wanted))
        if actual is None:
            raise ColumnMappingError(
                f"{source}: mapping for {canonical!r} points at column "
                f"{wanted!r}, which is not in the file. "
                f"Columns found: {', '.join(headers) or '(none)'}")
        mapping[canonical] = actual
        used.add(actual)
    # ``payment_id`` claims a bare ``id`` only if nothing else wants it;
    # order_id aliases are tried before it because order matters here.
    for canonical in ("order_id", "amount", "date", "fee", "refund",
                      "currency", "channel", "status", "type", "customer",
                      "payment_id"):
        if canonical in mapping:
            continue
        for alias in ALIASES[canonical]:
            actual = by_norm.get(alias)
            if actual is not None and actual not in used:
                mapping[canonical] = actual
                used.add(actual)
                break
    missing = [f for f in REQUIRED if f not in mapping]
    # A payments file may legitimately have blank order ids per-row, but
    # the column itself must exist to match on. Orders likewise.
    if missing:
        raise ColumnMappingError(
            f"{source}: could not find column(s) for {', '.join(missing)}. "
            f"Columns found: {', '.join(headers) or '(none)'}. "
            "Rename a column or pass a --config mapping file.")
    return mapping


_MONEY_JUNK = re.compile(r"[^0-9.\-]")


def parse_amount(raw: str) -> Decimal:
    """Parse ``$1,234.56``, ``(12.00)``, ``12.00 USD``, ``-3.5`` etc."""
    text = (raw or "").strip()
    if not text:
        raise InvalidOperation("empty amount")
    negative = text.startswith("(") and text.endswith(")")
    cleaned = _MONEY_JUNK.sub("", text.replace(",", ""))
    if cleaned in ("", "-", ".", "-."):
        raise InvalidOperation(f"unparseable amount: {raw!r}")
    value = Decimal(cleaned)
    return -abs(value) if negative else value


_DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d",
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
    "%m/%d/%Y",
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
    "%d %b %Y", "%b %d, %Y", "%d %B %Y",
)


def parse_date(raw: str) -> date | None:
    """Best-effort date parse; ``None`` when unrecognised (never raises).

    Ambiguous slash dates are read day-first (``03/04/2026`` = 3 April),
    matching most non-US exports; ISO dates are unambiguous and preferred.
    """
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _decode(data: bytes, encoding: str) -> str:
    if encoding != "auto":
        return data.decode(encoding)
    # utf-8-sig swallows an Excel BOM; gb18030 covers Chinese exports;
    # latin-1 never fails and is the last resort.
    for candidate in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(candidate)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def load_records(path: str | Path, *, source: str,
                 overrides: dict[str, str] | None = None,
                 encoding: str = "auto",
                 allow_blank_order_id: bool = False,
                 ) -> tuple[list[Record], list[RowError], dict[str, str]]:
    """Load one CSV into records. Bad rows become errors, never crashes.

    Returns ``(records, row_errors, column_mapping_used)``.
    """
    raw_bytes = Path(path).read_bytes()
    text = _decode(raw_bytes, encoding)
    if not text.strip():
        return [], [], {}
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = [h for h in (reader.fieldnames or []) if h and h.strip()]
    if not headers:
        return [], [], {}
    mapping = resolve_columns(headers, overrides, source=source)

    records: list[Record] = []
    errors: list[RowError] = []
    for index, row in enumerate(reader, start=1):
        if row is None or all(not (v or "").strip() for v in row.values()):
            continue  # blank spacer line, common in sheet exports

        def cell(canonical: str) -> str:
            header = mapping.get(canonical)
            return (row.get(header) or "").strip() if header else ""

        order_id = cell("order_id")
        raw_line = ",".join((row.get(h) or "") for h in headers)
        if not order_id and not allow_blank_order_id:
            errors.append(RowError(source, index, "missing order_id", raw_line))
            continue
        try:
            amount = parse_amount(cell("amount"))
        except (InvalidOperation, ValueError):
            errors.append(RowError(
                source, index,
                f"unparseable amount: {cell('amount')!r}", raw_line))
            continue

        def money(canonical: str) -> Decimal:
            value = cell(canonical)
            if not value:
                return Decimal("0")
            try:
                return abs(parse_amount(value))
            except (InvalidOperation, ValueError):
                return Decimal("0")

        mapped_headers = set(mapping.values())
        records.append(Record(
            order_id=order_id,
            amount=amount,
            row_number=index,
            date=parse_date(cell("date")),
            date_raw=cell("date"),
            fee=money("fee"),
            refund=money("refund"),
            currency=cell("currency").upper(),
            channel=cell("channel"),
            status=cell("status"),
            type=cell("type"),
            customer=cell("customer"),
            payment_id=cell("payment_id"),
            extra={h: (row.get(h) or "").strip()
                   for h in headers if h not in mapped_headers},
        ))
    return records, errors, mapping
