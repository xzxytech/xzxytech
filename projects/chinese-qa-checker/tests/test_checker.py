"""Tests for every check type, loaders, reports and CLI error handling.

Run:  PYTHONPATH=src python3 -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from chinese_qa_checker.checker import (  # noqa: E402
    GlossaryEntry, Segment, check_segments, extract_source_numbers,
    extract_target_numbers, load_glossary, load_segments, summarize)
from chinese_qa_checker.cli import main as cli_main  # noqa: E402
from chinese_qa_checker.report import render_markdown, write_xlsx  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def types_for(source, target, glossary=None):
    issues = check_segments([Segment("t1", source, target)], glossary or [])
    return {i.type for i in issues}


class TestNumbers(unittest.TestCase):
    def test_arabic_mismatch(self):
        self.assertIn("number_mismatch",
                      types_for("Save 20% today on all plans.", "所有套餐今天立省15%。"))

    def test_chinese_numeral_match(self):
        self.assertNotIn("number_mismatch", types_for(
            "This plan includes three user seats and unlimited projects.",
            "此套餐包含三个用户席位和无限项目。"))

    def test_chinese_numeral_mismatch(self):
        self.assertIn("number_mismatch", types_for(
            "You can invite up to ten team members.", "您最多可以邀请八名团队成员。"))

    def test_percent_chinese(self):
        self.assertEqual(extract_target_numbers("长百分之三十")["30"], 1)

    def test_chinese_compound_numerals(self):
        self.assertEqual(extract_target_numbers("一百二十三元")["123"], 1)
        self.assertEqual(extract_target_numbers("三万五千元")["35000"], 1)
        self.assertEqual(extract_target_numbers("一点五倍")["1.5"], 1)

    def test_idiomatic_yi_not_counted(self):
        # 一下 / 一起 / 一般 are not quantities and must not false-alarm.
        self.assertEqual(extract_target_numbers("请等一下，我们一起确认一般设置。"),
                         extract_target_numbers(""))

    def test_date_month_name_match(self):
        self.assertNotIn("number_mismatch", types_for(
            "Your subscription renews on March 3, 2027.",
            "您的订阅将于2027年3月3日续订。"))

    def test_date_mismatch(self):
        self.assertIn("number_mismatch", types_for(
            "The offer ends on October 10, 2026.", "优惠将于2026年10月1日结束。"))

    def test_may_is_not_a_month(self):
        self.assertNotIn("5", extract_source_numbers("You may cancel at any time."))

    def test_thousands_separator(self):
        self.assertNotIn("number_mismatch", types_for(
            "More than 10,000 customers trust our platform.",
            "超过10,000名客户信赖我们的平台。"))

    def test_currency_mismatch(self):
        self.assertIn("currency_mismatch", types_for(
            "The premium plan costs $12 per month.", "高级套餐每月12元。"))

    def test_currency_ok(self):
        self.assertNotIn("currency_mismatch", types_for(
            "Shipping to Europe costs 8.50 euros.", "配送至欧洲的费用为8.50欧元。"))


class TestTerminology(unittest.TestCase):
    GLOSSARY = [GlossaryEntry("checkout", "结账", ["结算台"]),
                GlossaryEntry("account", "账户", ["帐户"])]

    def test_forbidden_and_missing(self):
        found = types_for("Go to checkout now.", "前往结算台。", self.GLOSSARY)
        self.assertIn("terminology_forbidden", found)
        self.assertIn("terminology_missing", found)

    def test_approved_term_ok(self):
        found = types_for("Go to checkout to pay.", "前往结账付款。", self.GLOSSARY)
        self.assertNotIn("terminology_missing", found)
        self.assertNotIn("terminology_forbidden", found)

    def test_plural_source_term(self):
        found = types_for("Accounts are verified by email.",
                          "帐户通过电子邮件验证。", self.GLOSSARY)
        self.assertIn("terminology_forbidden", found)


class TestPunctuationAndScript(unittest.TestCase):
    def test_halfwidth_comma(self):
        self.assertIn("punctuation_halfwidth", types_for(
            "Thank you for your order, we will ship it soon.",
            "感谢您的订单, 我们会尽快发货。"))

    def test_halfwidth_period(self):
        self.assertIn("punctuation_halfwidth", types_for(
            "Payment failed. Please try another card.", "付款失败.请尝试使用其他银行卡。"))

    def test_decimal_point_not_flagged(self):
        self.assertNotIn("punctuation_halfwidth", types_for(
            "The new version 2.0 is now available for download.",
            "新版本2.0现已可供下载。"))

    def test_straight_quotes(self):
        self.assertIn("punctuation_quotes", types_for(
            'Click "Confirm" to continue with your order.',
            '点击"确认"继续您的订单。'))

    def test_ellipsis(self):
        self.assertIn("punctuation_ellipsis", types_for(
            "Loading your dashboard, please wait...", "正在加载您的仪表盘，请稍候..."))

    def test_traditional_characters(self):
        issues = check_segments([Segment(
            "t", "Please check your order status in the app.",
            "請在應用程式中查看訂單狀態。")])
        trad = [i for i in issues if i.type == "traditional_characters"]
        self.assertEqual(len(trad), 1)
        self.assertIn("請→请", trad[0].detail)

    def test_simplified_text_not_flagged_as_traditional(self):
        self.assertNotIn("traditional_characters", types_for(
            "Open Settings to update your profile and account details.",
            "打开设置，更新您的个人资料和账户信息。"))


class TestCompleteness(unittest.TestCase):
    def test_empty_translation(self):
        self.assertIn("empty_translation",
                      types_for("Enter the verification code.", ""))

    def test_untranslated_identical(self):
        self.assertIn("untranslated", types_for(
            "Your password has been changed.", "Your password has been changed."))

    def test_brand_name_exempt(self):
        self.assertNotIn("untranslated", types_for("iPhone", "iPhone"))

    def test_placeholder_missing(self):
        self.assertIn("placeholder_mismatch", types_for(
            "Hello {name}, you have {count} new messages.",
            "您好，您有新的消息，请及时查看。"))

    def test_placeholder_printf(self):
        self.assertIn("placeholder_mismatch", types_for(
            "Welcome back %s! Your balance is %d points.",
            "欢迎回来！您的积分余额为%d分。"))

    def test_placeholder_ok(self):
        self.assertNotIn("placeholder_mismatch", types_for(
            "Hi {name}, your order {order_id} has shipped.",
            "您好{name}，您的订单{order_id}已发货。"))

    def test_url_mismatch(self):
        self.assertIn("url_mismatch", types_for(
            "Visit https://example.com/help for more information.",
            "访问 https://example.com/support 获取更多信息。"))

    def test_length_too_short(self):
        self.assertIn("length_anomaly", types_for(
            "If you forget your password, you can reset it by following the "
            "link in the email we send to your registered address.",
            "忘记密码可重置。"))

    def test_length_too_long(self):
        self.assertIn("length_anomaly", types_for(
            "Please wait while we load your data.",
            "请您稍等片刻，我们正在为您努力加载您的全部数据信息，加载完成之后"
            "页面会自动刷新显示出来，请不要重复点击按钮，也不要关闭当前页面。"))

    def test_duplicate_source_inconsistent(self):
        issues = check_segments([
            Segment("a", "Add to cart", "加入购物车"),
            Segment("b", "Add to cart", "添加到购物篮"),
            Segment("c", "Free shipping", "配送免费"),
            Segment("d", "Free shipping", "配送免费"),
        ])
        dup_ids = {i.id for i in issues if i.type == "duplicate_source_inconsistent"}
        self.assertEqual(dup_ids, {"a", "b"})

    def test_repeated_text(self):
        self.assertIn("repeated_text", types_for(
            "Your order has been confirmed and is being prepared.",
            "您的订单已确认确认，正在准备中。"))

    def test_clean_segment_no_issues(self):
        self.assertEqual(types_for(
            "We will notify you by email when your package leaves our warehouse.",
            "包裹离开我们的仓库后，我们会通过电子邮件通知您。"), set())


class TestLoadersAndReports(unittest.TestCase):
    def test_load_csv_tsv_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "a.csv").write_text(
                "id,source_en,target_zh\n1,Hello world,你好世界\n", encoding="utf-8")
            (tmp / "a.tsv").write_text(
                "id\tsource_en\ttarget_zh\n1\tHello world\t你好世界\n", encoding="utf-8")
            (tmp / "a.json").write_text(json.dumps(
                [{"id": "1", "source_en": "Hello world", "target_zh": "你好世界"}]),
                encoding="utf-8")
            for name in ("a.csv", "a.tsv", "a.json"):
                segs = load_segments(tmp / name)
                self.assertEqual((segs[0].id, segs[0].target), ("1", "你好世界"))

    def test_load_glossary(self):
        entries = load_glossary(ROOT / "examples" / "glossary.csv")
        self.assertEqual(len(entries), 8)
        self.assertEqual(entries[0].forbidden, ["结算台"])

    def test_sample_example_statistics(self):
        segments = load_segments(ROOT / "examples" / "sample_bilingual.csv")
        glossary = load_glossary(ROOT / "examples" / "glossary.csv")
        issues = check_segments(segments, glossary)
        summary = summarize(segments, issues)
        self.assertEqual(summary["segments_checked"], 42)
        self.assertEqual(summary["total_issues"], 33)
        self.assertEqual(summary["by_severity"],
                         {"critical": 9, "major": 15, "minor": 9})
        self.assertEqual(summary["segments_clean"], 17)

    def test_markdown_report(self):
        segments = [Segment("1", "Save 20% today on all plans.", "所有套餐今天立省15%。")]
        md = render_markdown(segments, check_segments(segments), "demo.csv")
        self.assertIn("number_mismatch", md)
        self.assertIn("human native review", md)

    def test_xlsx_is_valid_and_styled(self):
        segments = load_segments(ROOT / "examples" / "sample_bilingual.csv")
        issues = check_segments(segments, load_glossary(ROOT / "examples" / "glossary.csv"))
        with tempfile.TemporaryDirectory() as tmp:
            out = write_xlsx(segments, issues, Path(tmp) / "issues.xlsx", "sample.csv")
            with zipfile.ZipFile(out) as z:
                names = set(z.namelist())
                self.assertIn("xl/worksheets/sheet1.xml", names)  # Summary
                self.assertIn("xl/worksheets/sheet2.xml", names)  # Issues
                styles = z.read("xl/styles.xml").decode()
                self.assertIn("FFF8CBAD", styles)  # critical fill
                issues_xml = z.read("xl/worksheets/sheet2.xml").decode()
                ElementTree.fromstring(issues_xml)  # well-formed XML
                self.assertIn("autoFilter", issues_xml)
                self.assertIn("frozen", issues_xml)
                self.assertIn("number_mismatch", issues_xml)


class TestCli(unittest.TestCase):
    def test_missing_input_friendly_error(self):
        self.assertEqual(cli_main(["no-such-file.csv"]), 2)

    def test_unknown_format_friendly_error(self):
        self.assertEqual(cli_main(
            [str(ROOT / "examples" / "sample_bilingual.csv"), "-f", "pdf"]), 2)

    def test_cli_run_and_fail_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = cli_main([str(ROOT / "examples" / "sample_bilingual.csv"),
                             "-g", str(ROOT / "examples" / "glossary.csv"),
                             "-o", tmp])
            self.assertEqual(code, 0)
            for name in ("issues.xlsx", "issues.csv", "report.md"):
                self.assertTrue((Path(tmp) / name).is_file(), name)
            code = cli_main([str(ROOT / "examples" / "sample_bilingual.csv"),
                             "-o", tmp, "--fail-on", "critical"])
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
