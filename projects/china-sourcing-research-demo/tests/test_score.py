import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from score import load, run, score  # noqa: E402

def row(**kw):
    base = {"supplier":"S","category":"c","market":"m","city":"Shenzhen","moq":100,
            "lead_days":7,"price_mid":5.0,"risk_note":""}
    base.update(kw); return base

def test_load_parses_types():
    rows = load()
    assert len(rows) == 8 and all(isinstance(r["moq"], int) for r in rows)

def test_price_mid_is_midpoint():
    r = [x for x in load() if x["supplier"].startswith("Supplier A")][0]
    assert abs(r["price_mid"] - 4.1) < 1e-9

def test_cheaper_scores_higher():
    rows = score([row(supplier="cheap", price_mid=2.0), row(supplier="dear", price_mid=10.0)])
    assert rows[0]["supplier"] == "cheap"

def test_low_moq_scores_higher():
    rows = score([row(supplier="low", moq=50), row(supplier="high", moq=500)])
    assert rows[0]["supplier"] == "low"

def test_short_lead_scores_higher():
    rows = score([row(supplier="fast", lead_days=5), row(supplier="slow", lead_days=20)])
    assert rows[0]["supplier"] == "fast"

def test_far_city_penalized():
    rows = score([row(supplier="near", city="Shenzhen"), row(supplier="far", city="Yiwu")])
    assert rows[0]["supplier"] == "near"

def test_score_bounds_and_visit_labels():
    for r in score(load()):
        assert 0 <= r["score"] <= 100 and r["visit"] in ("priority", "if time", "skip")

def test_sorted_within_category():
    rows = run()
    for cat in {r["category"] for r in rows}:
        scores = [r["score"] for r in rows if r["category"] == cat]
        assert scores == sorted(scores, reverse=True)

def test_every_category_has_a_priority_or_if_time():
    rows = score(load())
    for cat in {r["category"] for r in rows}:
        assert any(r["visit"] != "skip" for r in rows if r["category"] == cat)
