import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from reconcile import Row, dashboard, dedupe, load_rows, reconcile, run  # noqa: E402

BASE = Path(__file__).resolve().parent.parent / "data"


def R(oid, amount, channel="shopify", date="2026-12-20"):
    return Row(oid, date, channel, amount)


def test_exact_match():
    [r] = reconcile([R("A", 10.0)], [R("A", 10.0)])
    assert r.status == "matched"


def test_tolerance_boundary():
    [r] = reconcile([R("A", 10.00)], [R("A", 10.01)])
    assert r.status == "matched"
    [r2] = reconcile([R("A", 10.00)], [R("A", 10.02)])
    assert r2.status == "amount_mismatch"


def test_amount_mismatch_signed_diff():
    [r] = reconcile([R("A", 120.0)], [R("A", 118.5)])
    assert r.status == "amount_mismatch" and "-1.50" in r.detail


def test_missing_payment():
    [r] = reconcile([R("A", 10.0)], [])
    assert r.status == "missing_payment" and r.payment_amount is None


def test_unexpected_payment():
    [r] = reconcile([], [R("X", 77.0)])
    assert r.status == "unexpected_payment" and r.order_amount is None


def test_duplicate_first_wins_and_reported():
    kept, dupes = dedupe([R("A", 10.0), R("A", 99.0)])
    assert kept["A"].amount == 10.0
    assert len(dupes) == 1 and dupes[0].status == "duplicate"


def test_dashboard_match_rate_and_risk():
    orders = [R("A", 100.0), R("B", 50.0), R("C", 30.0)]
    results = reconcile(orders, [R("A", 100.0), R("B", 45.0)])
    d = dashboard(orders, results)
    assert d["total_orders"] == 3 and d["matched"] == 1
    assert d["match_rate"] == round(1 / 3, 4)
    assert d["exception_amount_at_risk"] == 35.0  # 5 mismatch + 30 missing


def test_dashboard_by_channel():
    orders = [R("A", 10.0, "shopify"), R("B", 20.0, "amazon"), R("C", 5.0, "shopify")]
    d = dashboard(orders, reconcile(orders, [R("A", 10.0), R("B", 20.0)]))
    assert d["by_channel"]["shopify"] == {"orders": 2, "revenue": 15.0, "exceptions": 1}
    assert d["by_channel"]["amazon"]["exceptions"] == 0


def test_demo_data_end_to_end():
    out = run(BASE / "orders.csv", BASE / "payments.csv")
    d = out["dashboard"]
    assert d["total_orders"] == 11 and d["matched"] == 9
    statuses = {e["order_id"]: e["status"] for e in out["exceptions"]}
    assert statuses["ORD-1002"] == "amount_mismatch"
    assert statuses["ORD-1006"] == "missing_payment"
    assert statuses["ORD-9999"] == "unexpected_payment"
    assert statuses["ORD-1010"] == "duplicate"


def test_load_rows_strips_and_rounds(tmp_path=None):
    rows = load_rows(BASE / "orders.csv")
    assert len(rows) == 12 and rows[0].order_id == "ORD-1001"
    assert rows[0].amount == 49.99
