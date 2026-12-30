"""Reconciliation engine: orders vs payments/settlements.

Matching is deliberately conservative. An order is only *matched* when
payments carrying its exact order id explain its amount (allowing for
fees netted from the payout, refunds, split/partial payments that sum
up, and a configurable tolerance). Anything that merely *looks* like a
match — same amount, close date, similar id — is reported as a
suggestion for a human to confirm; it is never auto-claimed, because
claiming the wrong payment hides a real missing payment.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from decimal import Decimal

from .csv_io import Record, RowError, normalise_order_id

ZERO = Decimal("0")

# Statuses that mean "this money never arrived / order never counted".
FAILED_PAYMENT_WORDS = ("failed", "declined", "void", "voided",
                        "cancelled", "canceled", "pending", "unpaid")
CANCELLED_ORDER_WORDS = ("cancelled", "canceled", "void", "voided")
REFUND_WORDS = ("refund", "chargeback", "reversal", "return")


@dataclass
class Options:
    tolerance: Decimal = Decimal("0.01")     # absolute, in currency units
    tolerance_pct: Decimal = ZERO            # e.g. Decimal("0.005") = 0.5%
    date_window_days: int = 7                # for suggestions only

    def allowed(self, order_amount: Decimal) -> Decimal:
        return max(self.tolerance, abs(order_amount) * self.tolerance_pct)


@dataclass
class Duplicate:
    source: str            # "orders" | "payments"
    record: Record
    reason: str
    kept_row: int          # row number of the row that was kept


@dataclass
class OrderResult:
    order: Record
    status: str            # matched* | partial_payment | overpaid |
                           # amount_mismatch | currency_mismatch |
                           # unmatched | cancelled
    payments: list[Record] = field(default_factory=list)
    gross_paid: Decimal = ZERO     # positive payments summed
    refunds: Decimal = ZERO        # refund payments + refund column
    fees: Decimal = ZERO
    net_received: Decimal = ZERO   # gross - refunds (fees: see note)
    difference: Decimal = ZERO     # explained - order amount (signed)
    note: str = ""

    @property
    def is_matched(self) -> bool:
        return self.status.startswith("matched")


@dataclass
class Suggestion:
    order: Record
    payment: Record
    score: int             # 0-100, higher = more likely
    reasons: list[str]


@dataclass
class Summary:
    order_rows: int = 0
    payment_rows: int = 0
    primary_orders: int = 0
    cancelled_orders: int = 0
    matched_orders: int = 0
    mismatch_orders: int = 0
    unmatched_orders: int = 0
    unmatched_payments: int = 0
    duplicate_rows: int = 0
    invalid_rows: int = 0
    suggested_matches: int = 0
    order_total: Decimal = ZERO          # primary, excl. cancelled
    matched_order_total: Decimal = ZERO
    received_total: Decimal = ZERO       # all non-duplicate payments, net
    fees_total: Decimal = ZERO
    refunds_total: Decimal = ZERO
    unmatched_order_total: Decimal = ZERO
    unmatched_payment_total: Decimal = ZERO
    mismatch_difference_total: Decimal = ZERO  # sum of |difference|
    by_channel: dict[str, dict] = field(default_factory=dict)

    @property
    def active_orders(self) -> int:
        return self.primary_orders - self.cancelled_orders

    @property
    def match_rate(self) -> Decimal:
        if not self.active_orders:
            return ZERO
        return Decimal(self.matched_orders) / Decimal(self.active_orders)

    @property
    def amount_at_risk(self) -> Decimal:
        """Money needing a human: unpaid orders + unexplained differences.

        Unmatched *payments* are reported separately — adding them here
        would double-count suggested pairs (one unpaid order + its likely
        payment are the same money seen from two sides).
        """
        return self.unmatched_order_total + self.mismatch_difference_total


@dataclass
class Result:
    order_results: list[OrderResult]
    unmatched_payments: list[Record]
    duplicates: list[Duplicate]
    suggestions: list[Suggestion]
    ignored_payments: list[Record]       # failed/pending, excluded
    row_errors: list[RowError]
    summary: Summary

    @property
    def matched(self) -> list[OrderResult]:
        return [r for r in self.order_results if r.is_matched]

    @property
    def mismatches(self) -> list[OrderResult]:
        return [r for r in self.order_results
                if r.status in ("partial_payment", "overpaid",
                                "amount_mismatch", "currency_mismatch")]

    @property
    def unmatched_orders(self) -> list[OrderResult]:
        return [r for r in self.order_results if r.status == "unmatched"]


def _contains(text: str, words: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(word in lowered for word in words)


def is_refund_payment(payment: Record) -> bool:
    return payment.amount < 0 or _contains(
        f"{payment.type} {payment.status}", REFUND_WORDS)


def _dedupe_orders(orders: list[Record]) -> tuple[list[Record], list[Duplicate]]:
    kept: dict[str, Record] = {}
    primary: list[Record] = []
    duplicates: list[Duplicate] = []
    for order in orders:
        first = kept.get(order.key)
        if first is None:
            kept[order.key] = order
            primary.append(order)
        else:
            same = "identical amount" if order.amount == first.amount \
                else f"different amount ({order.amount} vs {first.amount})"
            duplicates.append(Duplicate(
                "orders", order,
                f"order_id already seen on row {first.row_number} "
                f"({same}); first row kept, this row excluded from totals",
                first.row_number))
    return primary, duplicates


def _dedupe_payments(payments: list[Record],
                     ) -> tuple[list[Record], list[Duplicate]]:
    """Flag exact re-exports; genuine split payments are kept.

    A payment is a duplicate when its payment_id repeats, or — when no
    payment_id exists — when order id, amount, date, fee and refund all
    repeat exactly. Two split payments of the same amount with distinct
    payment ids are *not* duplicates.
    """
    seen_ids: dict[str, Record] = {}
    seen_rows: dict[tuple, Record] = {}
    kept: list[Record] = []
    duplicates: list[Duplicate] = []
    for payment in payments:
        pid = payment.payment_id.strip().casefold()
        row_key = (payment.key, payment.amount, payment.date,
                   payment.fee, payment.refund, payment.type.casefold())
        first = seen_ids.get(pid) if pid else seen_rows.get(row_key)
        if first is not None:
            why = (f"payment_id {payment.payment_id!r} already seen"
                   if pid else "exact duplicate of an earlier payment row")
            duplicates.append(Duplicate(
                "payments", payment,
                f"{why} (row {first.row_number}); excluded from totals — "
                "if this is a genuine second payment, give it a distinct "
                "payment_id in the export",
                first.row_number))
            continue
        if pid:
            seen_ids[pid] = payment
        else:
            seen_rows[row_key] = payment
        kept.append(payment)
    return kept, duplicates


def _classify(order: Record, payments: list[Record],
              options: Options) -> OrderResult:
    gross = sum((p.amount for p in payments
                 if not is_refund_payment(p)), ZERO)
    refund_payments = sum((abs(p.amount) for p in payments
                           if is_refund_payment(p)), ZERO)
    refund_column = sum((p.refund for p in payments), ZERO)
    refunds = refund_payments + refund_column
    fees = sum((p.fee for p in payments), ZERO)
    # A single settlement row often arrives already net of its refund:
    # amount 80 + refund column 20 explains a 100 order. A separate
    # refund *payment* row instead reduces what was received. Both are
    # normalised to: explained = gross + refund_column (+ fees if netted)
    # and net_received = gross - refund_payments - refund_column... but
    # when the refund column was already deducted from `amount`, net is
    # simply the amount. We cannot know which convention a file uses, so
    # matching tries the explanations and the note states which one fit.
    net_received = gross - refund_payments
    result = OrderResult(order=order, status="unmatched", payments=payments,
                         gross_paid=gross, refunds=refunds, fees=fees,
                         net_received=net_received)
    if not payments:
        if _contains(order.status, CANCELLED_ORDER_WORDS):
            result.status = "cancelled"
            result.note = "cancelled order with no payment; not an exception"
        else:
            result.note = "no payment carries this order_id"
            result.difference = -order.amount
        return result

    currencies = {p.currency for p in payments if p.currency}
    if order.currency and currencies and order.currency not in currencies:
        result.status = "currency_mismatch"
        result.difference = gross - order.amount
        result.note = (f"order currency {order.currency} but payment(s) in "
                       f"{', '.join(sorted(currencies))}; amounts not "
                       "compared across currencies")
        return result

    allowed = options.allowed(order.amount)
    # Paid then fully refunded is explained arithmetically, but it is
    # exactly what an owner wants flagged (chargeback? cancelled after
    # payment?) unless the order itself already says refunded/cancelled.
    if refunds > 0 and abs(gross - refund_payments) <= allowed \
            and not _contains(order.status,
                              REFUND_WORDS + CANCELLED_ORDER_WORDS):
        result.status = "amount_mismatch"
        result.difference = -order.amount
        result.note = ("fully refunded / reversed; nothing retained — "
                       "confirm this was expected")
        return result
    # Explanations, most plain first. Each: (status, explained, note).
    explanations = [
        ("matched", gross - refund_payments,
         "payments sum to the order amount"),
        ("matched_with_refund", gross + refund_column,
         f"order amount is explained once the {refunds} refund is "
         "accounted for; see the refunds column for the amount kept"),
        ("matched_net_of_fees", gross + fees,
         f"payout is net of {fees} in fees; gross explains the order"),
        ("matched_net_of_fees_and_refund", gross + fees + refund_column,
         f"payout is net of {fees} in fees and {refund_column} refunded"),
    ]
    seen_values: set[Decimal] = set()
    for status, explained, note in explanations:
        if explained in seen_values:
            continue
        seen_values.add(explained)
        if status != "matched" and refunds == 0 and fees == 0:
            continue
        if status == "matched_with_refund" and refunds == 0:
            continue
        if "fees" in status and fees == 0:
            continue
        if abs(explained - order.amount) <= allowed:
            result.status = status
            result.difference = explained - order.amount
            result.note = note
            if status == "matched" and refunds > 0:
                result.status = "matched_with_refund"
                result.note += f"; {refunds} refunded (refund column)"
            if len(payments) > 1:
                result.note += f"; {len(payments)} payment rows combined"
            return result

    explained = gross - refund_payments
    result.difference = explained - order.amount
    if explained == 0 and refunds > 0:
        result.status = "amount_mismatch"
        result.note = "fully refunded / reversed; nothing retained"
    elif explained < order.amount:
        result.status = "partial_payment"
        result.note = (f"paid {explained} of {order.amount}; "
                       f"short by {order.amount - explained}")
        if fees:
            result.note += f" (fees of {fees} do not explain the gap)"
    else:
        result.status = "overpaid"
        result.note = (f"paid {explained} against an order of "
                       f"{order.amount}; over by {explained - order.amount}")
    return result


def _edit_distance(a: str, b: str, cap: int = 3) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (ca != cb)))
        if min(current) > cap:
            return cap + 1
        previous = current
    return previous[-1]


def _suggest(unmatched_orders: list[OrderResult],
             unmatched_payments: list[Record],
             options: Options) -> list[Suggestion]:
    """Amount + date-window (+ similar id) suggestions. Never auto-claimed."""
    if not unmatched_orders or not unmatched_payments:
        return []
    by_amount = sorted(unmatched_payments, key=lambda p: p.amount)
    amounts = [p.amount for p in by_amount]
    suggestions: list[Suggestion] = []
    for result in unmatched_orders:
        order = result.order
        allowed = options.allowed(order.amount)
        lo = bisect.bisect_left(amounts, order.amount - allowed)
        hi = bisect.bisect_right(amounts, order.amount + allowed)
        # Also consider fee-netted amounts: payment + its fee == order.
        candidates = list(by_amount[lo:hi])
        for payment in unmatched_payments:
            if payment.fee and payment not in candidates and abs(
                    payment.amount + payment.fee - order.amount) <= allowed:
                candidates.append(payment)
        for payment in candidates:
            reasons = ["amount matches within tolerance"]
            score = 50
            if payment.fee and abs(payment.amount - order.amount) > allowed:
                reasons = [f"amount + fee ({payment.fee}) matches the order"]
                score = 45
            if order.date and payment.date:
                gap = abs((payment.date - order.date).days)
                if gap > options.date_window_days:
                    continue
                reasons.append(f"dates {gap} day(s) apart "
                               f"(window {options.date_window_days})")
                score += max(0, 30 - gap * 3)
            else:
                reasons.append("date missing on one side; not checked")
            if not payment.order_id.strip():
                reasons.append("payment has no order_id")
                score += 5
            else:
                distance = _edit_distance(
                    normalise_order_id(order.order_id),
                    normalise_order_id(payment.order_id))
                if distance <= 2:
                    reasons.append(
                        f"order ids look alike ({order.order_id!r} vs "
                        f"{payment.order_id!r}, edit distance {distance})")
                    score += 20 - distance * 5
            if order.currency and payment.currency \
                    and order.currency != payment.currency:
                continue
            suggestions.append(Suggestion(order, payment,
                                          min(score, 100), reasons))
    # One suggestion per payment: keep its best-scoring order.
    best: dict[int, Suggestion] = {}
    for suggestion in suggestions:
        key = id(suggestion.payment)
        if key not in best or suggestion.score > best[key].score:
            best[key] = suggestion
    return sorted(best.values(), key=lambda s: -s.score)


def reconcile(orders: list[Record], payments: list[Record],
              options: Options | None = None,
              row_errors: list[RowError] | None = None) -> Result:
    options = options or Options()
    primary_orders, order_dupes = _dedupe_orders(orders)
    kept_payments, payment_dupes = _dedupe_payments(payments)

    ignored = [p for p in kept_payments
               if _contains(p.status, FAILED_PAYMENT_WORDS)
               and not is_refund_payment(p)]
    active_payments = [p for p in kept_payments if p not in ignored]

    order_keys = {o.key for o in primary_orders}
    by_order: dict[str, list[Record]] = {}
    unmatched_payments: list[Record] = []
    for payment in active_payments:
        if payment.key and payment.key in order_keys:
            by_order.setdefault(payment.key, []).append(payment)
        else:
            unmatched_payments.append(payment)

    order_results = [_classify(order, by_order.get(order.key, []), options)
                     for order in primary_orders]
    # A cancelled order that *was* paid is an exception, not a pass.
    for result in order_results:
        if result.payments and _contains(result.order.status,
                                         CANCELLED_ORDER_WORDS) \
                and result.is_matched:
            result.status = "amount_mismatch"
            result.note = "order is cancelled but payment was received"

    duplicates = order_dupes + payment_dupes
    suggestions = _suggest(
        [r for r in order_results if r.status == "unmatched"],
        unmatched_payments, options)

    summary = Summary(
        order_rows=len(orders), payment_rows=len(payments),
        primary_orders=len(primary_orders),
        cancelled_orders=sum(1 for r in order_results
                             if r.status == "cancelled"),
        matched_orders=sum(1 for r in order_results if r.is_matched),
        mismatch_orders=sum(1 for r in order_results
                            if r.status in ("partial_payment", "overpaid",
                                            "amount_mismatch",
                                            "currency_mismatch")),
        unmatched_orders=sum(1 for r in order_results
                             if r.status == "unmatched"),
        unmatched_payments=len(unmatched_payments),
        duplicate_rows=len(duplicates),
        invalid_rows=len(row_errors or []),
        suggested_matches=len(suggestions),
        order_total=sum((r.order.amount for r in order_results
                         if r.status != "cancelled"), ZERO),
        matched_order_total=sum((r.order.amount for r in order_results
                                 if r.is_matched), ZERO),
        received_total=sum((p.amount for p in active_payments), ZERO),
        fees_total=sum((p.fee for p in active_payments), ZERO),
        refunds_total=sum(
            (abs(p.amount) if is_refund_payment(p) else p.refund
             for p in active_payments), ZERO),
        unmatched_order_total=sum(
            (r.order.amount for r in order_results
             if r.status == "unmatched"), ZERO),
        unmatched_payment_total=sum((p.amount for p in unmatched_payments),
                                    ZERO),
        mismatch_difference_total=sum(
            (abs(r.difference) for r in order_results
             if r.status in ("partial_payment", "overpaid",
                             "amount_mismatch")), ZERO),
    )
    for result in order_results:
        channel = result.order.channel or "(no channel)"
        bucket = summary.by_channel.setdefault(
            channel, {"orders": 0, "matched": 0, "order_total": ZERO})
        bucket["orders"] += 1
        bucket["matched"] += 1 if result.is_matched else 0
        if result.status != "cancelled":
            bucket["order_total"] += result.order.amount

    return Result(order_results=order_results,
                  unmatched_payments=unmatched_payments,
                  duplicates=duplicates, suggestions=suggestions,
                  ignored_payments=ignored,
                  row_errors=list(row_errors or []), summary=summary)
