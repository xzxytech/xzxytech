import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from analyze import feature_coverage, gaps, load, price_bands, run  # noqa: E402

def test_load_parses():
    rows = load(); assert len(rows) == 8 and rows[0]["price_usd"] == 24.99

def test_bands_partition_all_rows():
    bands = price_bands(load())
    assert sum(len(v) for v in bands.values()) == 8

def test_band_edges():
    rows = [{"price_usd": 19.99}, {"price_usd": 20.0}, {"price_usd": 30.0}]
    bands = price_bands(rows)
    assert len(bands["budget"]) == 1 and len(bands["mid"]) == 1 and len(bands["premium"]) == 1

def test_feature_coverage_counts():
    have, total = feature_coverage(load(), "subscription")
    assert (have, total) == (5, 8)

def test_gaps_found_on_demo_data():
    g = gaps(load())
    assert any("budget" in x for x in g)

def test_no_gap_when_covered():
    rows = [{"price_usd": 25.0, "rating": 4.8, "shipping_days": 2,
             "subscription": "yes", "free_returns": "yes"},
            {"price_usd": 15.0, "rating": 4.0, "shipping_days": 2,
             "subscription": "no", "free_returns": "yes"}]
    assert gaps(rows) == []

def test_run_end_to_end():
    assert len(run()) == 8

def test_median_price_sane():
    from statistics import median
    assert 20 < median(r["price_usd"] for r in load()) < 30
