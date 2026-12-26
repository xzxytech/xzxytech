import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from check import check_cue, check_timing, cps, load, run  # noqa: E402

def cue(text, start=0.0, end=2.0):
    return {"id": "t", "start": start, "end": end, "en_final": text}

def test_cps_math():
    assert cps("1234567890", 0.0, 2.0) == 5.0

def test_cps_zero_duration_inf():
    assert cps("x", 1.0, 1.0) == float("inf")

def test_short_cue_clean():
    assert check_cue(cue("Let's go."), "en_final") == []

def test_fast_reading_flagged():
    issues = check_cue(cue("x" * 40, 0.0, 1.0), "en_final")
    assert any("reading speed" in i for i in issues)

def test_long_line_flagged():
    issues = check_cue(cue("x" * 50, 0.0, 5.0), "en_final")
    assert any("line length" in i for i in issues)

def test_short_duration_flagged():
    assert any("duration" in i for i in check_cue(cue("Hi", 0.0, 0.4), "en_final"))

def test_empty_flagged():
    assert "empty cue" in check_cue(cue("  "), "en_final")

def test_overlap_detected():
    rows = [{"id": "1", "start": 0.0, "end": 2.0}, {"id": "2", "start": 1.5, "end": 3.0}]
    assert len(check_timing(rows)) == 1

def test_demo_finals_cleaner_than_drafts():
    rows = run()
    for lang in ("en", "fil"):
        draft = sum(len(check_cue(r, f"{lang}_draft")) for r in rows)
        final = sum(len(check_cue(r, f"{lang}_final")) for r in rows)
        assert draft > 0 and final == 0

def test_demo_timing_no_overlap():
    assert check_timing(load()) == []
