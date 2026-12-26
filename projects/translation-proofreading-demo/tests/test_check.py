import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from check import check_segment, numbers, placeholders, run  # noqa: E402

G = {"en-zh": {"bottle": "保温杯"}}

def seg(src, tgt, pair="en-zh"):
    return {"id": "t", "pair": pair, "source": src, "draft": tgt, "proofread": tgt}

def test_numbers_extracted():
    assert numbers("Save 20% over $50.50") == ["20", "50.50"]

def test_placeholders_extracted():
    assert placeholders("Hi {name}, order {order_id}") == ["{name}", "{order_id}"]

def test_clean_segment_no_issues():
    assert check_segment(seg("Ships in 3 days.", "3天内发货。"), G) == []

def test_number_change_flagged():
    assert any("number_mismatch" in i for i in check_segment(seg("3 days", "5天"), G))

def test_lost_placeholder_flagged():
    assert any("placeholder" in i for i in check_segment(seg("Order {id}", "订单"), G))

def test_glossary_drift_flagged():
    assert any("glossary" in i for i in check_segment(seg("This bottle", "这个瓶子"), G))

def test_glossary_ok():
    assert check_segment(seg("This bottle", "这款保温杯"), G) == []

def test_empty_target_flagged():
    assert "empty_target" in check_segment(seg("Hello", "  "), G)

def test_demo_draft_has_issues_proofread_clean():
    segs, gloss = run()
    draft = sum(len(check_segment(s, gloss, "draft")) for s in segs)
    proof = sum(len(check_segment(s, gloss, "proofread")) for s in segs)
    assert draft >= 5 and proof == 0

def test_three_language_pairs_present():
    segs, _ = run()
    assert {s["pair"] for s in segs} == {"en-zh", "en-es", "en-pt"}
