"""Tests for matching logic, CSV tolerance and outputs.

Run:  PYTHONPATH=src python3 -m unittest discover -s tests -v
  or: PYTHONPATH=src python3 -m pytest tests -q   (if pytest installed)
"""

from __future__ import annotations

import csv
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path

from order_reconciliation.cli import main as cli_main
from order_reconciliation.core import Options, reconcile
from order_reconciliation.csv_io import (ColumnMappingError, Record,
                                        load_records, parse_amount,
                                        parse_date)
from order_reconciliation.report import build_sheets, issue_rows, write_outputs

ROOT = Path(__file__).resolve().parent.parent


def order(order_id="ORD-1", amount="100.00", **kw):
    return Record(order_id=order_id, amount=Decimal(amount),
                  row_number=kw.pop("row_number", 1), **kw)


def payment(order_id="ORD-1", amount="100.00", **kw):
    kw.setdefault("payment_id", f"PAY-{order_id}-{amount}")
    return Record(order_id=order_id, amount=Decimal(amount),
                  row_number=kw.pop("row_number", 1), **kw)


def status_of(result, order_id="ORD-1"):
    return next(r.status for r in result.order_results
                if r.order.order_id == order_id)


class MatchingTests(unittest.TestCase):
    def test_exact_match(self):
        result = reconcile([order()], [payment()])
        self.assertEqual(status_of(result), "matched")
        self.assertEqual(result.summary.matched_orders, 1)
        self.assertEqual(result.summary.match_rate, Decimal("1"))

    def test_order_id_case_and_hash_insensitive(self):
        result = reconcile([order("#ord-1")], [payment("ORD-1")])
        self.assertEqual(status_of(result, "#ord-1"), "matched")

    def test_within_tolerance_matches(self):
        result = reconcile([order(amount="60.00")],
                           [payment(amount="60.01")])
        self.assertEqual(status_of(result), "matched")

    def test_outside_tolerance_is_partial(self):
        result = reconcile([order()], [payment(amount="99.98")])
        self.assertEqual(status_of(result), "partial_payment")

    def test_percentage_tolerance(self):
        options = Options(tolerance=Decimal("0"),
                          tolerance_pct=Decimal("0.01"))
        result = reconcile([order(amount="1000")],
                           [payment(amount="995")], options)
        self.assertEqual(status_of(result), "matched")

    def test_partial_payment_reports_shortfall(self):
        result = reconcile([order(amount="99.00")],
                           [payment(amount="50.00")])
        self.assertEqual(status_of(result), "partial_payment")
        self.assertEqual(result.order_results[0].difference,
                         Decimal("-49.00"))
        self.assertIn("short by 49.00", result.order_results[0].note)

    def test_overpaid(self):
        result = reconcile([order(amount="42.00")],
                           [payment(amount="45.00")])
        self.assertEqual(status_of(result), "overpaid")
        self.assertEqual(result.summary.mismatch_difference_total,
                         Decimal("3.00"))

    def test_split_payments_sum_to_match(self):
        result = reconcile(
            [order(amount="210.75")],
            [payment(amount="100.00", payment_id="P1"),
             payment(amount="110.75", payment_id="P2", row_number=2)])
        self.assertEqual(status_of(result), "matched")
        self.assertIn("2 payment rows", result.order_results[0].note)

    def test_fee_netted_payout_matches(self):
        result = reconcile(
            [order(amount="89.00")],
            [payment(amount="86.11", fee=Decimal("2.89"))])
        self.assertEqual(status_of(result), "matched_net_of_fees")

    def test_fee_does_not_excuse_real_shortfall(self):
        result = reconcile(
            [order(amount="89.00")],
            [payment(amount="80.00", fee=Decimal("2.89"))])
        self.assertEqual(status_of(result), "partial_payment")
        self.assertIn("do not explain", result.order_results[0].note)

    def test_refund_payment_row(self):
        result = reconcile(
            [order(amount="64.20")],
            [payment(amount="64.20", payment_id="P1"),
             payment(amount="-10.00", payment_id="P2", type="refund",
                     row_number=2)])
        self.assertEqual(status_of(result), "matched_with_refund")
        self.assertEqual(result.order_results[0].refunds, Decimal("10.00"))
        self.assertEqual(result.summary.refunds_total, Decimal("10.00"))

    def test_refund_column_already_deducted(self):
        result = reconcile(
            [order()], [payment(amount="80.00", refund=Decimal("20.00"))])
        self.assertEqual(status_of(result), "matched_with_refund")

    def test_fully_refunded_is_mismatch(self):
        result = reconcile(
            [order()],
            [payment(payment_id="P1"),
             payment(amount="-100.00", payment_id="P2", type="refund",
                     row_number=2)])
        self.assertEqual(status_of(result), "amount_mismatch")

    def test_unmatched_order_and_payment(self):
        result = reconcile([order("ORD-1")], [payment("ORD-9")])
        self.assertEqual(status_of(result), "unmatched")
        self.assertEqual(len(result.unmatched_payments), 1)
        self.assertEqual(result.summary.amount_at_risk, Decimal("100.00"))

    def test_currency_mismatch_not_matched_on_amount_alone(self):
        result = reconcile([order(currency="USD")],
                           [payment(currency="EUR")])
        self.assertEqual(status_of(result), "currency_mismatch")

    def test_cancelled_order_without_payment_is_not_exception(self):
        result = reconcile([order(status="cancelled")], [])
        self.assertEqual(status_of(result), "cancelled")
        self.assertEqual(result.summary.active_orders, 0)
        self.assertEqual(result.summary.order_total, Decimal("0"))

    def test_cancelled_order_with_payment_is_exception(self):
        result = reconcile([order(status="cancelled")], [payment()])
        self.assertEqual(status_of(result), "amount_mismatch")

    def test_failed_payment_ignored(self):
        result = reconcile([order()], [payment(status="failed")])
        self.assertEqual(status_of(result), "unmatched")
        self.assertEqual(len(result.ignored_payments), 1)
        self.assertEqual(result.summary.received_total, Decimal("0"))


class DuplicateTests(unittest.TestCase):
    def test_duplicate_order_excluded_from_totals(self):
        result = reconcile([order(), order(row_number=2)], [payment()])
        self.assertEqual(result.summary.primary_orders, 1)
        self.assertEqual(result.summary.order_total, Decimal("100.00"))
        self.assertEqual(len(result.duplicates), 1)
        self.assertEqual(result.duplicates[0].source, "orders")

    def test_duplicate_payment_id_excluded(self):
        result = reconcile(
            [order()],
            [payment(payment_id="P1"),
             payment(payment_id="P1", row_number=2)])
        self.assertEqual(status_of(result), "matched")
        self.assertEqual(result.summary.received_total, Decimal("100.00"))
        self.assertEqual(len(result.duplicates), 1)

    def test_exact_duplicate_payment_without_id(self):
        first = payment(payment_id="")
        second = payment(payment_id="", row_number=2)
        result = reconcile([order()], [first, second])
        self.assertEqual(len(result.duplicates), 1)
        self.assertEqual(status_of(result), "matched")

    def test_equal_split_payments_with_distinct_ids_kept(self):
        result = reconcile(
            [order(amount="100.00")],
            [payment(amount="50.00", payment_id="P1"),
             payment(amount="50.00", payment_id="P2", row_number=2)])
        self.assertEqual(result.duplicates, [])
        self.assertEqual(status_of(result), "matched")


class SuggestionTests(unittest.TestCase):
    def test_blank_id_payment_suggested_not_claimed(self):
        from datetime import date
        result = reconcile(
            [order("ORD-6", "15.99", date=date(2026, 1, 7))],
            [payment("", "15.99", date=date(2026, 1, 9))])
        self.assertEqual(status_of(result, "ORD-6"), "unmatched")
        self.assertEqual(len(result.suggestions), 1)
        self.assertEqual(result.summary.matched_orders, 0)

    def test_typo_order_id_suggested_with_high_score(self):
        from datetime import date
        result = reconcile(
            [order("ORD-1011", "27.30", date=date(2026, 1, 10))],
            [payment("ORD-101I", "27.30", date=date(2026, 1, 11))])
        self.assertEqual(len(result.suggestions), 1)
        self.assertGreaterEqual(result.suggestions[0].score, 85)

    def test_outside_date_window_not_suggested(self):
        from datetime import date
        result = reconcile(
            [order("ORD-6", "15.99", date=date(2026, 1, 1))],
            [payment("", "15.99", date=date(2026, 2, 1))],
            Options(date_window_days=7))
        self.assertEqual(result.suggestions, [])

    def test_different_amount_not_suggested(self):
        result = reconcile([order("ORD-6", "15.99")],
                           [payment("", "16.99")])
        self.assertEqual(result.suggestions, [])


class CsvLoadingTests(unittest.TestCase):
    def _write(self, directory, name, content, encoding="utf-8"):
        path = Path(directory) / name
        path.write_bytes(content.encode(encoding))
        return path

    def test_common_header_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp, "orders.csv",
                "Order Reference,Settlement Date,Net Amount,Fee\n"
                "ORD-1,2026-01-05,86.11,2.89\n")
            records, errors, mapping = load_records(
                path, source="payments", allow_blank_order_id=True)
        self.assertEqual(errors, [])
        self.assertEqual(mapping["order_id"], "Order Reference")
        self.assertEqual(mapping["amount"], "Net Amount")
        self.assertEqual(records[0].fee, Decimal("2.89"))

    def test_explicit_mapping_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp, "orders.csv",
                "Ref code,Money in\nORD-1,100.00\n")
            records, _, mapping = load_records(
                path, source="orders",
                overrides={"order_id": "Ref code", "amount": "Money in"})
        self.assertEqual(records[0].order_id, "ORD-1")
        self.assertEqual(mapping["amount"], "Money in")

    def test_missing_required_column_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, "orders.csv", "foo,bar\n1,2\n")
            with self.assertRaises(ColumnMappingError) as caught:
                load_records(path, source="orders")
        self.assertIn("foo", str(caught.exception))

    def test_utf8_bom_and_semicolon_delimiter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp, "orders.csv",
                "\ufefforder_id;amount\nORD-1;100.00\n")
            records, errors, _ = load_records(path, source="orders")
        self.assertEqual(errors, [])
        self.assertEqual(records[0].amount, Decimal("100.00"))

    def test_gb18030_chinese_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp, "orders.csv",
                "order_id,amount,channel\nORD-1,100.00,淘宝店\n",
                encoding="gb18030")
            records, errors, _ = load_records(path, source="orders")
        self.assertEqual(errors, [])
        self.assertEqual(records[0].channel, "淘宝店")

    def test_empty_file_and_header_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = self._write(tmp, "empty.csv", "")
            header_only = self._write(tmp, "h.csv", "order_id,amount\n")
            self.assertEqual(load_records(empty, source="orders")[0], [])
            self.assertEqual(
                load_records(header_only, source="orders")[0], [])
        result = reconcile([], [])
        self.assertEqual(result.summary.match_rate, Decimal("0"))

    def test_invalid_rows_reported_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                tmp, "orders.csv",
                "order_id,amount\nORD-1,100.00\nORD-2,not-money\n,50.00\n")
            records, errors, _ = load_records(path, source="orders")
        self.assertEqual(len(records), 1)
        self.assertEqual(len(errors), 2)

    def test_amount_parsing_variants(self):
        self.assertEqual(parse_amount("$1,234.56"), Decimal("1234.56"))
        self.assertEqual(parse_amount("(12.00)"), Decimal("-12.00"))
        self.assertEqual(parse_amount("12.00 USD"), Decimal("12.00"))
        self.assertEqual(parse_amount(" -3.5 "), Decimal("-3.5"))

    def test_date_parsing_variants(self):
        self.assertEqual(str(parse_date("2026-01-05")), "2026-01-05")
        self.assertEqual(str(parse_date("05/01/2026")), "2026-01-05")
        self.assertEqual(str(parse_date("2026-01-05T10:30:00")),
                         "2026-01-05")
        self.assertIsNone(parse_date("not a date"))


class OutputAndExampleTests(unittest.TestCase):
    def test_example_dataset_hand_checked_numbers(self):
        orders, o_err, _ = load_records(
            ROOT / "examples/orders.csv", source="orders")
        payments, p_err, _ = load_records(
            ROOT / "examples/payments.csv", source="payments",
            allow_blank_order_id=True)
        result = reconcile(orders, payments, row_errors=o_err + p_err)
        s = result.summary
        # Hand-checked against examples/*.csv (see README).
        self.assertEqual((s.order_rows, s.payment_rows), (15, 17))
        self.assertEqual(s.primary_orders, 14)
        self.assertEqual(s.cancelled_orders, 1)
        self.assertEqual(s.matched_orders, 9)
        self.assertEqual(s.active_orders, 13)
        self.assertEqual(s.mismatch_orders, 2)
        self.assertEqual(s.unmatched_orders, 2)
        self.assertEqual(s.unmatched_payments, 3)
        self.assertEqual(s.duplicate_rows, 2)
        self.assertEqual(s.suggested_matches, 2)
        self.assertEqual(s.order_total, Decimal("1163.73"))
        self.assertEqual(s.matched_order_total, Decimal("979.44"))
        self.assertEqual(s.received_total, Decimal("1181.85"))
        self.assertEqual(s.fees_total, Decimal("2.89"))
        self.assertEqual(s.refunds_total, Decimal("10.00"))
        self.assertEqual(s.unmatched_order_total, Decimal("43.29"))
        self.assertEqual(s.unmatched_payment_total, Decimal("120.29"))
        self.assertEqual(s.amount_at_risk, Decimal("95.29"))

    def test_workbook_has_required_sheets(self):
        result = reconcile([order()], [payment("ORD-9")])
        names = [name for name, _, _ in build_sheets(result, Options())]
        for required in ("Summary", "Matched", "Unmatched Orders",
                         "Unmatched Payments", "Amount Mismatches",
                         "Duplicates"):
            self.assertIn(required, names)

    def test_write_outputs_creates_three_files(self):
        result = reconcile([order()], [payment("ORD-9", "77.00")])
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_outputs(result, Options(), tmp,
                                  orders_name="o.csv",
                                  payments_name="p.csv")
            for path in paths.values():
                self.assertTrue(path.exists(), path)
            with zipfile.ZipFile(paths["excel"]) as archive:
                self.assertIn("xl/workbook.xml", archive.namelist())
            with open(paths["issues_csv"], newline="",
                      encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertTrue(any(r["issue_type"] == "unmatched_payment"
                                for r in rows))
            self.assertIn("Amount at risk",
                          paths["summary_md"].read_text(encoding="utf-8"))

    def test_issue_rows_cover_every_exception_kind(self):
        result = reconcile(
            [order("ORD-1", "99.00"), order("ORD-2", "10.00",
                                            row_number=2)],
            [payment("ORD-1", "50.00"), payment("ORD-9", "5.00",
                                                row_number=2)])
        kinds = {row["issue_type"] for row in issue_rows(result)}
        self.assertIn("partial_payment", kinds)
        self.assertIn("unmatched", kinds)
        self.assertIn("unmatched_payment", kinds)

    def test_cli_end_to_end_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = cli_main([str(ROOT / "examples/orders.csv"),
                             str(ROOT / "examples/payments.csv"),
                             "--out-dir", str(out)])
            self.assertEqual(code, 0)
            self.assertTrue((out / "reconciliation.xlsx").exists())
            code = cli_main([str(ROOT / "examples/orders.csv"),
                             str(ROOT / "examples/payments.csv"),
                             "--out-dir", str(out),
                             "--fail-on-exceptions"])
            self.assertEqual(code, 2)
            self.assertEqual(cli_main(["/no/such.csv", "/no/such2.csv"]), 1)


if __name__ == "__main__":
    unittest.main()
