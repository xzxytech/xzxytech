"""Claim extraction and transparent risk grading.

This module structures a human fact-checking workflow. It deliberately
does NOT decide whether a claim is true: it finds checkable assertions,
explains why each one is risky to publish unverified, and suggests the
kind of primary source a reviewer should open. The verdict columns in
the generated workbook are left for a person to fill in with evidence.
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass, field

# ---------------------------------------------------------------- signals

_PERCENT_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|percent\b|％)|百分之[一二三四五六七八九十百\d]+", re.I)
_MONEY_RE = re.compile(
    r"(?:[$€£¥￥]\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|bn|million|billion|thousand))?"
    r"|\d[\d,]*(?:\.\d+)?\s?(?:dollars?|euros?|pounds?|yuan|rmb|usd|eur|gbp|元|美元|欧元|英镑|万元|亿元)\b)",
    re.I,
)
_NUMBER_RE = re.compile(r"(?<![\d.,])\d[\d,]*(?:\.\d+)?(?:\s?(?:x|×|times|倍))?(?![\d])")
_SPELLED_NUMBER_RE = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    r"(?:\s+(?:hundred|thousand|million|billion))?"
    r"\s+(?!(?:of|the|and|or|is|are|was|were|in|on|to|for|with|that|this)\b)[a-z]{3,}\b"
    r"|\b(?:hundreds|thousands|millions|billions)\s+of\b",
    re.I,
)
_DATE_RE = re.compile(
    r"\b(?:19|20)\d{2}\b"
    r"|\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b"
    r"|\b\d{1,2}/\d{1,2}/(?:19|20)?\d{2}\b"
    r"|\b(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+(?:19|20)\d{2})?\b"
    r"|\b\d{1,2}\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"(?:\s+(?:19|20)\d{2})?\b"
    r"|\d{4}\s*年(?:\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?)?"
    r"|\d{1,2}\s*月\s*\d{1,2}\s*日",
    re.I,
)
_VAGUE_DATE_RE = re.compile(
    r"\b(?:last|next|this)\s+(?:year|month|quarter|week)\b|\b(?:recently|nowadays)\b|去年|今年|明年|最近",
    re.I,
)
_ABSOLUTE_RE = re.compile(
    r"\b(?:always|never|everyone|everybody|nobody|no one|all|none|every|any|"
    r"guaranteed?|guarantees|proven|100\s?%|risk[- ]free|zero risk|"
    r"best|worst|fastest|slowest|cheapest|largest|biggest|smallest|leading|"
    r"#\s?1|number one|world'?s first|first[- ]ever|only|unique|unmatched|"
    r"revolutionary|game[- ]changing|miracle)\b"
    r"|#\s?1\b|永远|从不|所有人|没人|保证|百分之百|最好|最快|最便宜|最大|第一|唯一|领先|无风险|包治",
    re.I,
)
_RANKING_RE = re.compile(
    r"#\s?\d+\b|\btop\s+\d+\b|\branked?\s+(?:first|second|third|\d+)\b|排名第|前\s*\d+\s*名",
    re.I,
)
_MEDICAL_RE = re.compile(
    r"\b(?:cure[sd]?|treatment|diagnos\w+|disease|illness|cancer|diabetes|"
    r"blood pressure|cholesterol|symptom\w*|vaccine\w*|clinical|patient\w*|"
    r"doctor\w*|medical|health(?:y|ier|iest)?|weight loss|lose weight|"
    r"side effects?|dosage|drug\w*|therapy|infection\w*|virus|bacteria|"
    r"mental health|anxiety|depression|immune|inflammation|supplement\w*)\b"
    r"|治疗|治愈|疾病|癌症|糖尿病|血压|疫苗|临床|患者|医生|健康|减肥|副作用|药物|感染|免疫",
    re.I,
)
_FINANCIAL_RE = re.compile(
    r"\b(?:invest\w*|stock\w*|shares?|revenue|profit\w*|earnings|roi|return on investment|"
    r"interest rate\w*|loan\w*|mortgage\w*|tax(?:es)?|salary|salaries|income|"
    r"market (?:size|share|cap)|valuation|dividend\w*|crypto\w*|bitcoin|"
    r"passive income|financial|bankrupt\w*|funding|raised \$)\b"
    r"|投资|股票|营收|利润|收益|利率|贷款|房贷|税|工资|收入|市场规模|估值|加密货币|理财",
    re.I,
)
_LEGAL_RE = re.compile(
    r"\b(?:legal(?:ly)?|illegal|law\w*|regulation\w*|regulator\w*|compliance|"
    r"compliant|gdpr|hipaa|copyright|trademark|patent\w*|lawsuit\w*|court\w*|"
    r"liable|liability|contract\w*|license[sd]?|banned|prohibited|required by law)\b"
    r"|法律|法规|监管|合规|版权|商标|专利|诉讼|法院|合同|许可证|禁止|违法",
    re.I,
)
_ATTRIBUTION_RE = re.compile(
    r"\b(?:studies show|research shows|experts say|scientists say|according to|"
    r"data shows|surveys? (?:show|found)|reports? (?:show|say)|it is (?:known|proven))\b"
    r"|研究表明|专家表示|数据显示|据报道|调查显示",
    re.I,
)
_VAGUE_QUANT_RE = re.compile(
    r"\b(?:most|many|majority|significantly|dramatically|rapidly|huge|massive|"
    r"countless|millions of|thousands of|almost all|nearly all)\b"
    r"|大多数|许多|显著|大幅|迅速|成千上万|数百万",
    re.I,
)
_COMPARISON_RE = re.compile(
    r"\b(?:more|less|faster|slower|cheaper|better|worse|higher|lower|bigger|smaller)"
    r"\s+than\b|\bcompared (?:to|with)\b|\bversus\b|\bvs\.?\b|比.+?(?:更|多|少|快|便宜)",
    re.I,
)
_PREDICTION_RE = re.compile(
    r"\b(?:will|expected to|forecast\w*|predicted to|projected to|by 20\d{2})\b"
    r"|预计|预测|将会|到\s*20\d{2}\s*年",
    re.I,
)
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,}(?:\.[A-Z]+)*\b")
_CAMEL_RE = re.compile(r"\b[a-z]+[A-Z][A-Za-z]*\b|\b[A-Z][a-z]+[A-Z][A-Za-z]*\b")
_PROPER_SEQ_RE = re.compile(r"\b[A-Z][a-z]+(?:\s+(?:[A-Z][a-z]+|of|the|and|for)){1,4}\b")
_URL_RE = re.compile(r"https?://\S+|www\.\S+|\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_IMPERATIVE_START_RE = re.compile(
    r"^(?:click|follow|try|use|add|mix|open|download|sign up|check out|"
    r"read|watch|listen|buy now|get started|learn more|discover|join|"
    r"请|点击|关注|下载|使用|打开)\b",
    re.I,
)
_OPINION_RE = re.compile(
    r"\b(?:i think|i believe|in my opinion|we feel|beautiful|delicious|lovely|"
    r"amazing|wonderful|fantastic|great choice|you(?:'ll| will) love)\b"
    r"|我认为|我觉得|很漂亮|很好吃",
    re.I,
)

# (signal key, claim type, points, reason template)
_SIGNAL_RULES = [
    ("percent", "percentage / statistic", 35, "specific percentage — verify numerator, denominator and date"),
    ("money", "money / price", 35, "specific money amount — prices and figures go stale and need a dated source"),
    ("number", "quantity / statistic", 25, "specific number — a wrong digit is the most common AI drafting error"),
    ("date", "date", 25, "specific date or year — check it against a primary record, not another article"),
    ("medical", "medical / health", 35, "medical or health wording — high harm if wrong; needs clinical-grade evidence"),
    ("financial", "financial", 35, "financial wording — regulated territory; needs filings or official data"),
    ("legal", "legal / regulatory", 35, "legal or regulatory wording — needs the actual rule text, not a summary"),
    ("absolute", "absolute / superlative", 35, "absolute or superlative wording — one counterexample falsifies it; soften unless proven"),
    ("ranking", "ranking", 30, "ranking claim — meaningless without the ranking's method and date"),
    ("attribution", "attributed claim", 20, "attributed to a source — open that source and check it says this"),
    ("comparison", "comparison", 15, "comparison claim — both sides need the same basis and date"),
    ("prediction", "prediction / forecast", 15, "future claim — label it as a forecast with its source and horizon"),
    ("vague_quantity", "vague quantity", 10, "vague quantity — ask 'how many, out of how many, when?'"),
    ("vague_date", "vague date", 10, "vague time reference — pin it to a date or it ages badly"),
    ("named_entity", "named entity", 10, "names a specific person, company, product or place — check spelling and role"),
]

_SOURCE_SUGGESTIONS = {
    "percent": "official statistics / original dataset + methodology note",
    "money": "official pricing page (with capture date) or company filing / annual report",
    "number": "original dataset or official statistics release",
    "date": "primary announcement, filing or archive record",
    "medical": "peer-reviewed paper / systematic review; regulator or clinical guideline",
    "financial": "company filing / annual report; regulator or exchange data",
    "legal": "statute, regulation or regulator guidance (primary text)",
    "absolute": "primary evidence for the claim + a deliberate search for counterexamples",
    "ranking": "the ranking itself: publisher, methodology and date",
    "attribution": "the cited study/report itself, not coverage of it",
    "comparison": "both sides from primary sources on the same basis and date",
    "prediction": "the forecaster's report: assumptions, horizon and date",
    "vague_quantity": "a source with the actual count and denominator",
    "vague_date": "a dated primary record to replace the vague reference",
    "named_entity": "official company / organisation page or filing",
}
_DEFAULT_SOURCE = "the primary source closest to the claim (not another summary)"

STATUS_OPTIONS = ["Not checked", "In progress", "Checked", "Needs follow-up", "Cannot verify"]
VERDICT_OPTIONS = [
    "Supported",
    "Partly supported",
    "Unsupported",
    "Contradicted",
    "Outdated",
    "Opinion / not checkable",
]


@dataclass
class Claim:
    text: str
    claim_id: str = ""
    types: list[str] = field(default_factory=list)
    risk: str = "Low"  # High | Medium | Low
    risk_score: int = 0
    reasons: list[str] = field(default_factory=list)
    suggested_sources: list[str] = field(default_factory=list)
    status: str = "Not checked"
    verdict: str = ""
    evidence_url: str = ""
    evidence_date: str = ""
    reviewer: str = ""
    notes: str = ""
    source_location: str = ""
    signals: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- grading

_MONTH_RE = re.compile(
    r"\b(?:january|february|march|april|may|june|july|august|september|"
    r"october|november|december)\b", re.I)


def _has_proper_noun(sentence: str) -> bool:
    sentence = _MONTH_RE.sub("month", sentence)
    if _ACRONYM_RE.search(sentence) or _CAMEL_RE.search(sentence):
        return True
    # Capitalised sequence that is not just the sentence opening.
    for match in _PROPER_SEQ_RE.finditer(sentence):
        if match.start() > 0:
            return True
    # Single capitalised word mid-sentence (after a lowercase word).
    return bool(re.search(r"\b[a-z]+\s+[A-Z][a-z]{2,}\b", sentence))


def detect_signals(sentence: str) -> list[str]:
    """Return the checkable-signal keys present in one sentence."""
    text = _URL_RE.sub(" ", sentence)
    found: list[str] = []
    if _PERCENT_RE.search(text):
        found.append("percent")
    if _MONEY_RE.search(text):
        found.append("money")
    # A bare number counts only if it is not already the percent/money/date.
    scrubbed = _RANKING_RE.sub(" ", _PERCENT_RE.sub(" ", _MONEY_RE.sub(" ", _DATE_RE.sub(" ", text))))
    if _NUMBER_RE.search(scrubbed) or _SPELLED_NUMBER_RE.search(scrubbed):
        found.append("number")
    if _DATE_RE.search(text):
        found.append("date")
    elif _VAGUE_DATE_RE.search(text):
        found.append("vague_date")
    if _MEDICAL_RE.search(text):
        found.append("medical")
    if _FINANCIAL_RE.search(text):
        found.append("financial")
    if _LEGAL_RE.search(text):
        found.append("legal")
    if _ABSOLUTE_RE.search(text):
        found.append("absolute")
    if _RANKING_RE.search(text):
        found.append("ranking")
    if _ATTRIBUTION_RE.search(text):
        found.append("attribution")
    if _COMPARISON_RE.search(text):
        found.append("comparison")
    if _PREDICTION_RE.search(text):
        found.append("prediction")
    if _VAGUE_QUANT_RE.search(text):
        found.append("vague_quantity")
    if _has_proper_noun(text):
        found.append("named_entity")
    return found


def grade_claim(claim: Claim) -> Claim:
    """Fill types / risk / reasons / suggested sources from the text.

    Transparent points system (see README rule table): High >= 25,
    Medium >= 10, Low < 10. Any specific number, date, regulated-domain
    term or absolute wording is therefore High on its own.
    """
    signals = detect_signals(claim.text)
    claim.signals = signals
    rules = {key: (ctype, points, reason) for key, ctype, points, reason in _SIGNAL_RULES}
    score = 0
    types: list[str] = []
    reasons: list[str] = []
    sources: list[str] = []
    for key in signals:
        ctype, points, reason = rules[key]
        score += points
        if ctype not in types:
            types.append(ctype)
        reasons.append(reason)
        suggestion = _SOURCE_SUGGESTIONS.get(key, _DEFAULT_SOURCE)
        if suggestion not in sources:
            sources.append(suggestion)
    if not signals:
        types = ["general assertion"]
        reasons = ["no numeric, dated, regulated or absolute signal — still needs a source if published as fact"]
        sources = [_DEFAULT_SOURCE]
    claim.types = types
    claim.risk_score = min(score, 100)
    claim.risk = "High" if score >= 25 else "Medium" if score >= 10 else "Low"
    claim.reasons = reasons
    claim.suggested_sources = sources
    return claim


# ---------------------------------------------------------------- extraction

_ABBREV_RE = re.compile(r"\b(?:e\.g|i\.e|etc|vs|Dr|Mr|Mrs|Ms|Prof|Inc|Ltd|Corp|U\.S|U\.K|approx|Co|St|No)\.", re.I)


def split_sentences(text: str) -> list[str]:
    protected = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", "\x00"), text)
    protected = re.sub(r"(\d)\.(\d)", lambda m: m.group(1) + "\x00" + m.group(2), protected)
    parts = re.split(r"(?<=[.!?。！？])\s+|\n{2,}", protected)
    return [p.replace("\x00", ".").strip() for p in parts if p and p.strip()]


def _clean_markdown_line(line: str) -> str | None:
    """Return prose text for a line, or None for non-assertion lines."""
    stripped = line.strip()
    if not stripped:
        return None
    if re.match(r"^#{1,6}\s", stripped):  # heading: a label, not an assertion
        return None
    if re.match(r"^[-*_]{3,}$", stripped):  # horizontal rule
        return None
    if stripped.startswith("|"):
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c or "-") for c in cells):
            return None  # table separator
        return "; ".join(c for c in cells if c)
    stripped = re.sub(r"^>\s?", "", stripped)  # blockquote
    stripped = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", stripped)  # bullet / numbering
    stripped = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", stripped)  # image -> alt
    stripped = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", stripped)  # link -> text
    stripped = re.sub(r"(\*\*|__|\*|_|`)", "", stripped)
    return stripped.strip() or None


def extract_claims(text: str) -> list[Claim]:
    """Extract checkable assertions from prose / Markdown text.

    Wrapped paragraph lines are joined before sentence splitting, so a
    claim that wraps across lines stays one claim. A sentence is kept
    when it carries at least one checkable signal (number, date,
    regulated term, absolute wording, named entity, …). Pure opinion
    and bare instructions are skipped unless they also carry a hard
    signal. Headings, code fences and HTML comments are ignored.
    """
    claims: list[Claim] = []
    hard = {"percent", "money", "number", "date", "medical",
            "financial", "legal", "absolute", "ranking"}

    def process(block: str, start_line: int) -> None:
        for sentence in split_sentences(block):
            sentence = sentence.strip(" \t")
            if len(sentence) < 8:
                continue
            signals = detect_signals(sentence)
            if not signals:
                continue
            if _IMPERATIVE_START_RE.match(sentence) and not (hard & set(signals)):
                continue
            if _OPINION_RE.search(sentence) and not (hard & set(signals)):
                continue
            claims.append(grade_claim(Claim(
                text=sentence,
                source_location=f"line {start_line}",
            )))

    block_lines: list[str] = []
    block_start = 1
    in_fence = False

    def flush() -> None:
        nonlocal block_lines
        if block_lines:
            process(" ".join(block_lines), block_start)
            block_lines = []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            flush()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not stripped or stripped.startswith("<!--"):
            flush()
            continue
        if re.match(r"^#{1,6}\s", stripped) or re.match(r"^[-*_]{3,}$", stripped):
            flush()
            continue
        is_bullet = bool(re.match(r"^(?:[-*+]|\d+[.)])\s+", stripped))
        is_table = stripped.startswith("|")
        line = _clean_markdown_line(raw_line)
        if not line:
            flush()
            continue
        if is_bullet or is_table:
            flush()
            process(line, lineno)
            continue
        if not block_lines:
            block_start = lineno
        block_lines.append(line)
    flush()
    return claims


def claims_from_lines(text: str) -> list[Claim]:
    """One claim per non-empty line (a hand-written claims list)."""
    claims = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        cleaned = _clean_markdown_line(line)
        if not cleaned:
            continue
        claims.append(grade_claim(Claim(text=cleaned, source_location=f"line {lineno}")))
    return claims


# ---------------------------------------------------------------- CSV input

_CLAIM_ALIASES = {"claim", "claims", "text", "statement", "assertion", "sentence", "断言", "声明"}
_FIELD_ALIASES = {
    "status": {"status", "check_status", "核查状态"},
    "verdict": {"verdict", "conclusion", "结论"},
    "evidence_url": {"evidence_url", "evidence", "source_url", "证据链接", "来源"},
    "evidence_date": {"evidence_date", "checked_date", "核查日期"},
    "reviewer": {"reviewer", "checked_by", "核查人"},
    "notes": {"notes", "note", "备注"},
    "source_location": {"source_location", "location", "出处"},
}


def claims_from_csv(text: str) -> list[Claim]:
    """Parse a CSV of claims, preserving any review fields already filled."""
    if not text.strip():
        return []
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return []
    header = [c.strip().casefold() for c in rows[0]]
    claim_col = next((i for i, h in enumerate(header) if h in _CLAIM_ALIASES), None)
    claims: list[Claim] = []
    if claim_col is None:
        # No recognisable header: first column of every row is a claim.
        data_rows, claim_col = rows, 0
        col_map: dict[str, int] = {}
    else:
        data_rows = rows[1:]
        col_map = {}
        for field_name, aliases in _FIELD_ALIASES.items():
            for i, h in enumerate(header):
                if h in aliases:
                    col_map[field_name] = i
                    break
    for offset, row in enumerate(data_rows):
        if claim_col >= len(row) or not row[claim_col].strip():
            continue
        claim = Claim(text=row[claim_col].strip(),
                      source_location=f"csv row {offset + (2 if col_map or claim_col else 1)}")
        for field_name, idx in col_map.items():
            if idx < len(row) and row[idx].strip():
                setattr(claim, field_name, row[idx].strip())
        claims.append(grade_claim(claim))
    return claims


# ---------------------------------------------------------------- dedupe / summary

def _normalise(text: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", text.casefold()).strip()


def dedupe_claims(claims: list[Claim]) -> tuple[list[Claim], int]:
    """Drop exact repeats (case/punctuation-insensitive), keep first.

    Later duplicates' source locations are merged into the kept claim's
    notes so the audit trail shows the claim appeared more than once.
    """
    seen: dict[str, Claim] = {}
    kept: list[Claim] = []
    removed = 0
    for claim in claims:
        key = _normalise(claim.text)
        if key in seen:
            removed += 1
            first = seen[key]
            if claim.source_location and claim.source_location != first.source_location:
                extra = f"also at {claim.source_location}"
            else:
                extra = "repeated in source"
            first.notes = f"{first.notes}; {extra}".strip("; ") if first.notes else extra
            continue
        seen[key] = claim
        kept.append(claim)
    for i, claim in enumerate(kept, start=1):
        claim.claim_id = f"C{i:03d}"
    return kept, removed


def summarise(claims: list[Claim], duplicates_removed: int = 0) -> dict:
    by_risk = Counter(c.risk for c in claims)
    by_type: Counter[str] = Counter()
    for claim in claims:
        by_type.update(claim.types)
    by_status = Counter(c.status or "Not checked" for c in claims)
    checked = sum(1 for c in claims if c.verdict.strip())
    return {
        "total": len(claims),
        "duplicates_removed": duplicates_removed,
        "high": by_risk.get("High", 0),
        "medium": by_risk.get("Medium", 0),
        "low": by_risk.get("Low", 0),
        "by_type": dict(by_type.most_common()),
        "by_status": dict(by_status.most_common()),
        "with_verdict": checked,
        "without_verdict": len(claims) - checked,
    }


def prioritised(claims: list[Claim]) -> list[Claim]:
    """Review queue order: highest risk score first, document order breaks ties."""
    order = {id(c): i for i, c in enumerate(claims)}
    return sorted(claims, key=lambda c: (-c.risk_score, order[id(c)]))
