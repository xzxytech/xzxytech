import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from qa import audit, check_pair, placeholders, run  # noqa: E402

BASE = Path(__file__).resolve().parent.parent / "data"
GLOSSARY = {"refund": {"approved": "退款", "forbidden": ["退钱"]}}


def checks(issues):
    return {i.check for i in issues}


def test_clean_pair_no_issues():
    assert check_pair("k", "Welcome, {name}!", "欢迎，{name}！", {}) == []


def test_missing_and_empty():
    assert checks(check_pair("k", "Hello", None, {})) == {"missing_key"}
    assert checks(check_pair("k", "Hello", "  ", {})) == {"empty"}


def test_untranslated_identical():
    assert "untranslated" in checks(check_pair("k", "Save now", "Save now", {}))


def test_placeholder_mismatch():
    issues = check_pair("k", "You have {count} items", "您有商品", {})
    assert "placeholder_mismatch" in checks(issues)


def test_placeholder_formats():
    assert placeholders("Hi %s, {name}, %1$s") == ["%1$s", "%s", "{name}"]


def test_number_mismatch():
    issues = check_pair("k", "Free over $50", "满 $60 免运费", {})
    assert "number_mismatch" in checks(issues)


def test_glossary_forbidden_and_missing():
    issues = check_pair("k", "Refund policy", "退钱政策", GLOSSARY)
    assert "glossary_forbidden" in checks(issues)
    assert "glossary_missing" in checks(issues)


def test_halfwidth_punctuation():
    issues = check_pair("k", "Delete?", "删除此商品?无法撤销", {})
    assert "halfwidth_punctuation" in checks(issues)


def test_leftover_english():
    issues = check_pair("k", "Check size guide", "请查看 size guide", {})
    assert "leftover_english" in checks(issues)


def test_extra_key_and_counts():
    out = audit({"a": "Hello"}, {"a": "你好", "b": "多余"}, {})
    assert out["keys_checked"] == 1 and out["warnings"] == 1 and out["errors"] == 0


def test_demo_data_end_to_end():
    out = run(BASE)
    assert out["keys_checked"] == 12
    by_key = {}
    for d in out["details"]:
        by_key.setdefault(d["key"], set()).add(d["check"])
    assert "placeholder_mismatch" in by_key["cart_items"]
    assert "number_mismatch" in by_key["free_shipping"]
    assert "untranslated" in by_key["discount"]
    assert "empty" in by_key["support_hours"]
    assert "missing_key" in by_key["track_order"]
    assert "extra_key" in by_key["promo_banner"]
    assert "welcome" not in by_key and "checkout" not in by_key
