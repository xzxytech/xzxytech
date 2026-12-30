"""Core checks for English -> Simplified Chinese bilingual segments.

Design notes (informed by the check *categories* used by open-source
localization QA tools such as Okapi CheckMate and Translate Toolkit's
pofilter; no code copied): mechanical, deterministic pre-checks only.
This tool flags candidates for a human native reviewer; it does not
judge meaning, tone, or fluency.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

SEVERITIES = ("critical", "major", "minor")


@dataclass
class Segment:
    id: str
    source: str
    target: str


@dataclass
class GlossaryEntry:
    source_term: str
    approved: str
    forbidden: list[str] = field(default_factory=list)


@dataclass
class Issue:
    id: str
    type: str
    severity: str
    source: str
    target: str
    detail: str
    suggestion: str

    def as_row(self) -> dict[str, str]:
        return {
            "id": self.id, "type": self.type, "severity": self.severity,
            "source_en": self.source, "target_zh": self.target,
            "detail": self.detail, "suggestion": self.suggestion,
        }


# ---------------------------------------------------------------- loading

_ID_KEYS = ("id", "key", "segment_id", "string_id")
_SRC_KEYS = ("source_en", "source", "en", "english", "source_text")
_TGT_KEYS = ("target_zh", "target", "zh", "chinese", "translation", "target_text", "zh_cn")


def _pick(row: dict, keys: tuple[str, ...]) -> str:
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for k in keys:
        if k in lowered and lowered[k] is not None:
            return str(lowered[k])
    return ""


def load_segments(path: str | Path) -> list[Segment]:
    """Load CSV / TSV / JSON bilingual file.

    CSV/TSV columns: id, source_en, target_zh (aliases accepted).
    JSON: a list of objects with those keys, or an object mapping
    id -> {"source_en": ..., "target_zh": ...}.
    """
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        rows: list[dict] = []
        if isinstance(data, dict):
            for key, val in data.items():
                if isinstance(val, dict):
                    rows.append({"id": key, **val})
                else:
                    rows.append({"id": key, "target_zh": val})
        elif isinstance(data, list):
            rows = [r for r in data if isinstance(r, dict)]
        else:
            raise ValueError("JSON input must be a list of objects or an id->object map")
    elif suffix in (".csv", ".tsv", ".txt"):
        text = p.read_text(encoding="utf-8-sig")
        delimiter = "\t" if suffix == ".tsv" or "\t" in text.splitlines()[0] else ","
        rows = list(csv.DictReader(text.splitlines(), delimiter=delimiter))
        if not rows or not any(_pick(r, _SRC_KEYS) for r in rows):
            raise ValueError(
                "No source column found. Expected header: id,source_en,target_zh")
    else:
        raise ValueError(f"Unsupported input format: {suffix} (use .csv, .tsv or .json)")

    segments = []
    for i, row in enumerate(rows, start=1):
        segments.append(Segment(
            id=_pick(row, _ID_KEYS) or f"row-{i}",
            source=_pick(row, _SRC_KEYS),
            target=_pick(row, _TGT_KEYS),
        ))
    return segments


def load_glossary(path: str | Path) -> list[GlossaryEntry]:
    """Glossary CSV/TSV: source_term, approved_zh, forbidden_zh (; separated)."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    delimiter = "\t" if p.suffix.lower() == ".tsv" or "\t" in text.splitlines()[0] else ","
    entries = []
    for row in csv.DictReader(text.splitlines(), delimiter=delimiter):
        lowered = {str(k).strip().lower(): (v or "") for k, v in row.items()}
        term = (lowered.get("source_term") or lowered.get("term") or lowered.get("en") or "").strip()
        approved = (lowered.get("approved_zh") or lowered.get("approved")
                    or lowered.get("zh") or lowered.get("target_term") or "").strip()
        forbidden_raw = (lowered.get("forbidden_zh") or lowered.get("forbidden") or "").strip()
        if term and approved:
            entries.append(GlossaryEntry(
                term, approved,
                [f.strip() for f in re.split(r"[;；|]", forbidden_raw) if f.strip()]))
    return entries


# ---------------------------------------------------------------- numbers

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
_MONTHS.update({m[:3]: v for m, v in list(_MONTHS.items())})

_EN_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
            "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
            "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
            "nineteen": 19}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
            "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_EN_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000,
              "billion": 1_000_000_000}

_ZH_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_ZH_UNITS = {"十": 10, "百": 100, "千": 1_000, "万": 10_000, "亿": 100_000_000}
# Measure / unit words that make a lone Chinese numeral a real quantity.
_ZH_MEASURES = "名位个年月日天小时分钟秒元块钱人次件条张台本套份岁号楼层倍折成步公里米厘米千克克升页行列项种款笔单台套组批箱瓶盒袋"

_PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}]+\}\}|\{[^{}]+\}|\$\{[^}]+\}|%\([^)]+\)[a-zA-Z]|%[sdif]|</?[a-zA-Z][^>]*>")
_URL_RE = re.compile(r"https?://\S+|www\.\S+|[\w.+-]+@[\w-]+\.[\w.]+")


def _parse_zh_number(s: str) -> float | None:
    """Parse a Chinese numeral like 一百二十三 / 三万五千 / 一点五 / 十五."""
    if "点" in s:
        int_part, _, frac_part = s.partition("点")
        whole = _parse_zh_number(int_part) if int_part else 0
        if whole is None or not frac_part or any(c not in _ZH_DIGITS for c in frac_part):
            return None
        return whole + float("0." + "".join(str(_ZH_DIGITS[c]) for c in frac_part))
    total, section, number = 0.0, 0.0, None
    for ch in s:
        if ch in _ZH_DIGITS:
            number = float(_ZH_DIGITS[ch])
        elif ch in _ZH_UNITS:
            unit = _ZH_UNITS[ch]
            if unit >= 10_000:
                section = (section + (number or 0)) * unit
                total += section
                section, number = 0.0, None
            else:
                section += (number if number is not None else 1) * unit
                number = None
        else:
            return None
    return total + section + (number or 0)


def _fmt_num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


def extract_source_numbers(text: str) -> Counter:
    """Numbers from English source: Arabic, month names, English number words."""
    t = _URL_RE.sub(" ", _PLACEHOLDER_RE.sub(" ", text))
    nums: Counter = Counter()
    # Month names -> month number (so "October 10, 2025" == 2025年10月10日)
    def _month(m: re.Match) -> str:
        nums[_fmt_num(_MONTHS[m.group(0).lower()])] += 1
        return " "
    # Only when adjacent to a day/year number, so "you may ..." / "march on"
    # are not mistaken for dates.
    _month_pat = "|".join(sorted(_MONTHS, key=len, reverse=True))
    t = re.sub(r"\b(?:" + _month_pat + r")\b(?=\s+\d)", _month, t, flags=re.I)
    t = re.sub(r"(?<=\d )\b(?:" + _month_pat + r")\b", _month, t, flags=re.I)
    t = re.sub(r"(?<=\d  )\b(?:" + _month_pat + r")\b", _month, t, flags=re.I)
    # Arabic numbers (thousands separators, decimals, % handled by value)
    def _arabic(m: re.Match) -> str:
        nums[_fmt_num(float(m.group(0).replace(",", "")))] += 1
        return " "
    t = re.sub(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", _arabic, t)
    # English number-word phrases: "twenty", "one hundred", "three thousand"
    words = re.findall(r"[a-z]+", t.lower())
    i = 0
    while i < len(words):
        if words[i] in _EN_ONES or words[i] in _EN_TENS:
            value, current, consumed = 0, 0, 0
            j = i
            while j < len(words):
                w = words[j]
                if w in _EN_ONES:
                    current += _EN_ONES[w]
                elif w in _EN_TENS:
                    current += _EN_TENS[w]
                elif w in _EN_SCALES:
                    scale = _EN_SCALES[w]
                    if scale == 100:
                        current = max(current, 1) * 100
                    else:
                        value += max(current, 1) * scale
                        current = 0
                elif w == "and" and consumed:
                    pass
                else:
                    break
                consumed += 1
                j += 1
            # A lone "one" is often a pronoun/article ("one of the..."); only
            # count it when part of a larger phrase. Lone "a/an" never counts.
            if not (consumed == 1 and words[i] == "one"):
                nums[_fmt_num(value + current)] += 1
            i = j
        else:
            i += 1
    return nums


def extract_target_numbers(text: str) -> Counter:
    """Numbers from Chinese target: Arabic + Chinese numerals + 百分之X."""
    t = _URL_RE.sub(" ", _PLACEHOLDER_RE.sub(" ", text))
    nums: Counter = Counter()

    def _percent(m: re.Match) -> str:
        v = _parse_zh_number(m.group(1))
        if v is not None:
            nums[_fmt_num(v)] += 1
        return " "
    t = re.sub(r"百分之([零〇一二两三四五六七八九十百千万亿点]+)", _percent, t)

    def _arabic(m: re.Match) -> str:
        nums[_fmt_num(float(m.group(0).replace(",", "")))] += 1
        return " "
    t = re.sub(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", _arabic, t)

    # Chinese numerals: count a run only if it has a unit, is multi-digit,
    # or a lone digit is followed by a measure word (avoids 一下/一起/一般).
    for m in re.finditer(r"[零〇一二两三四五六七八九十百千万亿点]+", t):
        run = m.group(0).strip("点")
        if not run:
            continue
        nxt = t[m.end():m.end() + 1]
        has_unit = any(c in _ZH_UNITS or c == "点" for c in run)
        if has_unit or len(run) >= 2 or nxt in _ZH_MEASURES:
            v = _parse_zh_number(run)
            if v is not None:
                nums[_fmt_num(v)] += 1
    return nums


_CURRENCIES = [
    (r"\$|\bUSD\b|\bdollars?\b", ("美元", "$", "USD"), "USD ($)"),
    (r"€|\bEUR\b|\beuros?\b", ("欧元", "€", "EUR"), "EUR (€)"),
    (r"£|\bGBP\b|\bpounds?\b", ("英镑", "£", "GBP"), "GBP (£)"),
    (r"¥|\bCNY\b|\bRMB\b|\byuan\b", ("元", "¥", "CNY", "人民币"), "CNY (¥)"),
]


# ---------------------------------------------------------------- traditional

# Common Traditional -> Simplified pairs (unambiguous forms only; characters
# shared by both scripts are intentionally excluded to avoid false alarms).
TRAD_TO_SIMP: dict[str, str] = {'們': '们', '麼': '么', '這': '这', '個': '个', '為': '为', '與': '与', '於': '于', '來': '来', '時': '时', '會': '会', '還': '还', '進': '进', '過': '过', '點': '点', '開': '开', '關': '关', '閉': '闭', '問': '问', '題': '题', '說': '说', '話': '话', '語': '语', '讀': '读', '寫': '写', '聽': '听', '見': '见', '觀': '观', '視': '视', '頻': '频', '頁': '页', '錄': '录', '選': '选', '擇': '择', '設': '设', '計': '计', '訂': '订', '購': '购', '買': '买', '賣': '卖', '價': '价', '錢': '钱', '幣': '币', '銀': '银', '帳': '账', '號': '号', '碼': '码', '郵': '邮', '電': '电', '腦': '脑', '機': '机', '軟': '软', '體': '体', '網': '网', '絡': '络', '連': '连', '結': '结', '擊': '击', '確': '确', '認': '认', '驗': '验', '證': '证', '冊': '册', '員': '员', '戶': '户', '門': '门', '間': '间', '聞': '闻', '閱': '阅', '覽': '览', '歷': '历', '曆': '历', '應': '应', '該': '该', '須': '须', '務': '务', '勞': '劳', '動': '动', '產': '产', '業': '业', '場': '场', '廠': '厂', '庫': '库', '運': '运', '輸': '输', '達': '达', '遞': '递', '裝': '装', '損': '损', '壞': '坏', '換': '换', '審': '审', '準': '准', '備': '备', '發': '发', '條': '条', '細': '细', '則': '则', '規': '规', '範': '范', '圍': '围', '內': '内', '刪': '删', '儲': '储', '復': '复', '製': '制', '貼': '贴', '複': '复', '轉': '转', '導': '导', '匯': '汇', '檔': '档', '資': '资', '夾': '夹', '壓': '压', '縮': '缩', '臺': '台', '灣': '湾', '廣': '广', '東': '东', '龍': '龙', '馬': '马', '車': '车', '飛': '飞', '飯': '饭', '館': '馆', '飲': '饮', '樂': '乐', '藥': '药', '醫': '医', '學': '学', '師': '师', '課': '课', '練': '练', '習': '习', '試': '试', '報': '报', '顯': '显', '圖': '图', '聲': '声', '響': '响', '調': '调', '顏': '颜', '紅': '红', '綠': '绿', '藍': '蓝', '黃': '黄', '簡': '简', '單': '单', '雜': '杂', '難': '难', '輕': '轻', '長': '长', '寬': '宽', '遠': '远', '邊': '边', '裡': '里', '後': '后', '國': '国', '際': '际', '區': '区', '縣': '县', '鄉': '乡', '鎮': '镇', '莊': '庄', '橋': '桥', '燈': '灯', '樓': '楼', '層': '层', '廳': '厅', '廚': '厨', '衛': '卫', '廁': '厕', '頭': '头', '臉': '脸', '鏡': '镜', '脣': '唇', '齒': '齿', '頸': '颈', '愛': '爱', '緒': '绪', '歡': '欢', '厭': '厌', '惡': '恶', '懼': '惧', '驚': '惊', '嚇': '吓', '憂': '忧', '慮': '虑', '煩': '烦', '惱': '恼', '悶': '闷', '萬': '万', '億': '亿', '圓': '圆', '總': '总', '經': '经', '濟': '济', '貿': '贸', '財': '财', '農': '农', '環': '环', '況': '况', '質': '质', '檢': '检', '測': '测', '標': '标', '優': '优', '熱': '热', '暢': '畅', '銷': '销', '貨': '货', '專': '专', '屬': '属', '權': '权', '禮': '礼', '贈': '赠', '積': '积', '兌': '兑', '態': '态', '費': '费', '諮': '咨', '詢': '询', '聯': '联', '繫': '系', '註': '注', '畫': '画', '瀏': '浏', '尋': '寻', '鍵': '键', '詞': '词', '傳': '传', '請': '请', '狀': '状', '載': '载', '盤': '盘', '讓': '让', '給': '给', '對': '对', '從': '从', '將': '将', '沒': '没', '遲': '迟', '適': '适', '遷': '迁', '遺': '遗', '鄰': '邻', '釋': '释', '書': '书'}

_CJK_RE = re.compile(r"[一-鿿]")
_HALFWIDTH_PUNCT = {",": "，", ";": "；", ":": "：", "?": "？", "!": "！"}


def _has_cjk(s: str) -> bool:
    return bool(_CJK_RE.search(s))


# ---------------------------------------------------------------- checks

def _check_segment(seg: Segment, glossary: list[GlossaryEntry],
                   min_ratio: float, max_ratio: float) -> list[Issue]:
    issues: list[Issue] = []
    src, tgt = seg.source.strip(), seg.target.strip()

    def add(type_: str, severity: str, detail: str, suggestion: str) -> None:
        issues.append(Issue(seg.id, type_, severity, seg.source, seg.target,
                            detail, suggestion))

    if src and not tgt:
        add("empty_translation", "critical",
            "Target is empty while source has content.",
            "Translate this segment or confirm it is intentionally blank.")
        return issues
    if not src:
        return issues

    # Untranslated / copied source (single-token brands like "iPhone" exempt)
    src_words = re.findall(r"[A-Za-z]+", src)
    if len(src_words) >= 2 and tgt.lower() == src.lower():
        add("untranslated", "critical",
            "Target is identical to the English source.",
            "Provide the Simplified Chinese translation.")
    elif len(src_words) >= 3 and not _has_cjk(tgt):
        add("untranslated", "major",
            "Target contains no Chinese characters; it looks untranslated.",
            "Translate into Simplified Chinese, or confirm a brand/term exception.")

    # Placeholders / variables / inline tags
    src_ph = Counter(_PLACEHOLDER_RE.findall(src))
    tgt_ph = Counter(_PLACEHOLDER_RE.findall(tgt))
    if src_ph != tgt_ph:
        missing = list((src_ph - tgt_ph).elements())
        extra = list((tgt_ph - src_ph).elements())
        parts = []
        if missing:
            parts.append(f"missing in target: {', '.join(missing)}")
        if extra:
            parts.append(f"unexpected in target: {', '.join(extra)}")
        add("placeholder_mismatch", "critical",
            "Placeholder/tag mismatch (" + "; ".join(parts) + ").",
            "Restore placeholders exactly as in the source; a broken "
            "placeholder can crash the UI or drop user data.")

    # Numbers (Arabic / Chinese numerals / % / dates / month names)
    src_nums = extract_source_numbers(src)
    tgt_nums = extract_target_numbers(tgt)
    if src_nums != tgt_nums:
        missing = list((src_nums - tgt_nums).elements())
        extra = list((tgt_nums - src_nums).elements())
        parts = []
        if missing:
            parts.append(f"source numbers not found in target: {', '.join(missing)}")
        if extra:
            parts.append(f"target numbers not in source: {', '.join(extra)}")
        add("number_mismatch", "critical",
            "Number mismatch (" + "; ".join(parts) + ").",
            "Verify every figure against the source, including dates, "
            "percentages and amounts.")
    # Currency markers
    for pattern, markers, label in _CURRENCIES:
        if re.search(pattern, src, flags=re.I) and not any(m in tgt for m in markers):
            add("currency_mismatch", "major",
                f"Source uses {label} but no matching currency marker in target.",
                f"Keep the {label} amount explicit (e.g. add the currency name); "
                "do not silently convert or drop the currency.")

    # URLs / emails must survive unchanged
    src_urls = Counter(u.rstrip(".,)") for u in _URL_RE.findall(src))
    tgt_urls = Counter(u.rstrip(".,)") for u in _URL_RE.findall(tgt))
    if src_urls != tgt_urls:
        add("url_mismatch", "major",
            f"URL/email mismatch. Source: {list(src_urls)}; target: {list(tgt_urls)}.",
            "Copy URLs and email addresses exactly; do not translate them.")

    # Glossary terminology
    for entry in glossary:
        if re.search(r"[A-Za-z]", entry.source_term):
            found = re.search(r"\b" + re.escape(entry.source_term) + r"(?:s|es)?\b",
                              src, flags=re.I)
        else:
            found = entry.source_term in src
        if not found:
            continue
        for bad in entry.forbidden:
            if bad in tgt:
                add("terminology_forbidden", "major",
                    f"Forbidden rendering “{bad}” used for “{entry.source_term}”.",
                    f"Use the approved term “{entry.approved}”.")
        if entry.approved not in tgt:
            add("terminology_missing", "major",
                f"Approved term “{entry.approved}” for “{entry.source_term}” "
                "not found in target.",
                f"Use “{entry.approved}” consistently, or update the glossary "
                "if a different rendering was agreed.")

    # Traditional characters leaking into Simplified text
    trad_found = sorted({c for c in tgt if c in TRAD_TO_SIMP})
    if trad_found:
        pairs = ", ".join(f"{c}→{TRAD_TO_SIMP[c]}" for c in trad_found)
        add("traditional_characters", "major",
            f"Traditional Chinese character(s) in Simplified target: {pairs}.",
            "Replace with the Simplified forms shown; check the whole file "
            "for a Traditional-source copy-paste.")

    # Punctuation: half-width marks inside Chinese text
    if _has_cjk(tgt):
        cleaned = _PLACEHOLDER_RE.sub(" ", _URL_RE.sub(" ", tgt))
        bad_punct = []
        for i, ch in enumerate(cleaned):
            prev = cleaned[i - 1] if i else ""
            nxt = cleaned[i + 1] if i + 1 < len(cleaned) else ""
            if ch in _HALFWIDTH_PUNCT and (_has_cjk(prev) or _has_cjk(nxt)):
                bad_punct.append(f"{ch}→{_HALFWIDTH_PUNCT[ch]}")
            elif ch == "." and (_has_cjk(prev) or _has_cjk(nxt)):
                bad_punct.append(".→。")
        if bad_punct:
            add("punctuation_halfwidth", "minor",
                "Half-width punctuation in Chinese text: "
                + ", ".join(sorted(set(bad_punct))) + ".",
                "Use full-width Chinese punctuation (，。；：？！) in Chinese sentences.")
        if re.search(r'"[^"]*[一-鿿][^"]*"', tgt):
            add("punctuation_quotes", "minor",
                "Straight English quotes around Chinese text.",
                "Use Chinese quotes “……” (or 《》 for titles).")
        if re.search(r"\([^)]*[一-鿿][^)]*\)", tgt):
            add("punctuation_parentheses", "minor",
                "Half-width parentheses around Chinese text.",
                "Use full-width parentheses （……）.")
        if "..." in tgt:
            add("punctuation_ellipsis", "minor",
                "Three dots (...) used as ellipsis in Chinese text.",
                "Use the Chinese ellipsis …….")
        if re.search(r"\s+[，。；：？！、]", tgt):
            add("punctuation_spacing", "minor",
                "Space before Chinese punctuation.",
                "Remove the space; Chinese punctuation attaches to the preceding text.")
        if re.search(r"[，。；：？！]{2,}", tgt):
            add("punctuation_doubled", "minor",
                "Doubled Chinese punctuation marks.",
                "Keep a single punctuation mark.")
        # Missing sentence-final punctuation
        if re.search(r"[.!?]$", src) and len(src) >= 25 and not re.search(
                r"[。！？…」”）]$", tgt):
            add("punctuation_missing_end", "minor",
                "Source is a full sentence but target has no sentence-final punctuation.",
                "End the Chinese sentence with 。！ or ？ as appropriate.")

    # Length anomaly (character ratio; Chinese is normally shorter than English)
    src_len = len(re.sub(r"\s", "", src))
    tgt_len = len(re.sub(r"\s", "", tgt))
    if src_len >= 30:
        ratio = tgt_len / src_len
        if ratio < min_ratio or ratio > max_ratio:
            direction = "much shorter" if ratio < min_ratio else "much longer"
            add("length_anomaly", "minor",
                f"Target is {direction} than expected "
                f"(target/source character ratio {ratio:.2f}, "
                f"expected roughly {min_ratio:.2f}–{max_ratio:.2f}).",
                "Check for omitted content, added explanations, or a "
                "misaligned segment pair.")

    # Doubled words / double spaces in target
    if re.search(r"([一-鿿]{2,})\1", tgt):
        m = re.search(r"([一-鿿]{2,})\1", tgt)
        add("repeated_text", "minor",
            f"Repeated text “{m.group(0)}” in target.",
            "Remove the duplication if it is a copy-paste error.")
    return issues


def check_segments(segments: list[Segment],
                   glossary: list[GlossaryEntry] | None = None,
                   min_ratio: float = 0.18,
                   max_ratio: float = 1.40) -> list[Issue]:
    """Run all checks. Duplicate-source consistency is checked across rows."""
    glossary = glossary or []
    issues: list[Issue] = []
    for seg in segments:
        issues.extend(_check_segment(seg, glossary, min_ratio, max_ratio))

    # Same source translated differently (inconsistent duplicates)
    by_source: dict[str, list[Segment]] = defaultdict(list)
    for seg in segments:
        key = re.sub(r"\s+", " ", seg.source.strip().lower())
        if key:
            by_source[key].append(seg)
    for group in by_source.values():
        targets = {re.sub(r"\s+", "", s.target.strip()) for s in group if s.target.strip()}
        if len(group) > 1 and len(targets) > 1:
            ids = ", ".join(s.id for s in group)
            variants = " / ".join(sorted({s.target.strip() for s in group if s.target.strip()}))
            for seg in group:
                issues.append(Issue(
                    seg.id, "duplicate_source_inconsistent", "major",
                    seg.source, seg.target,
                    f"Same source translated differently across segments {ids}: {variants}.",
                    "Pick one approved rendering and apply it everywhere "
                    "(or document why context requires a difference)."))

    order = {s.id: i for i, s in enumerate(segments)}
    sev_rank = {"critical": 0, "major": 1, "minor": 2}
    issues.sort(key=lambda x: (order.get(x.id, 0), sev_rank[x.severity], x.type))
    return issues


def summarize(segments: list[Segment], issues: list[Issue]) -> dict:
    by_severity = Counter(i.severity for i in issues)
    by_type = Counter(i.type for i in issues)
    flagged = {i.id for i in issues}
    return {
        "segments_checked": len(segments),
        "segments_with_issues": len(flagged),
        "segments_clean": len(segments) - len(flagged),
        "total_issues": len(issues),
        "by_severity": {s: by_severity.get(s, 0) for s in SEVERITIES},
        "by_type": dict(sorted(by_type.items(), key=lambda kv: -kv[1])),
    }
