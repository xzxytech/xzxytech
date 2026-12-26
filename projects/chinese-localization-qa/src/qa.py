"""English -> Simplified Chinese localization QA.

Self-built demo with synthetic strings. Mechanical checks only: this
tool flags issues for a human reviewer, it does not judge translation
style. No network, no paid dependencies.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

PLACEHOLDER = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}|%[sd]|%\d+\$[sd]")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
CJK = re.compile(r"[一-鿿]")
# Half-width punctuation that should normally be full-width in Chinese UI copy.
HALFWIDTH = {",": "，", ";": "；", ":": "：", "?": "？", "!": "！"}
# English words allowed to remain (brand / tech terms) in this demo.
ALLOWED_LATIN = {"SKU", "ID", "App", "Wi-Fi", "USB"}


@dataclass
class Issue:
    key: str
    check: str
    severity: str  # error | warning
    detail: str


def placeholders(text: str) -> list[str]:
    return sorted(PLACEHOLDER.findall(text))


def check_pair(key: str, source: str, target: str | None,
               glossary: dict[str, dict]) -> list[Issue]:
    issues: list[Issue] = []
    if target is None:
        return [Issue(key, "missing_key", "error", "key absent in target file")]
    if not target.strip():
        return [Issue(key, "empty", "error", "translation is empty")]
    if target.strip() == source.strip():
        issues.append(Issue(key, "untranslated", "error", "target identical to source"))
    if placeholders(source) != placeholders(target):
        issues.append(Issue(key, "placeholder_mismatch", "error",
                            f"source {placeholders(source)} vs target {placeholders(target)}"))
    if NUMBER.findall(source) != NUMBER.findall(target):
        issues.append(Issue(key, "number_mismatch", "error",
                            f"source numbers {NUMBER.findall(source)} vs target {NUMBER.findall(target)}"))
    for term, rule in glossary.items():
        if term.lower() in source.lower():
            if rule["approved"] not in target:
                issues.append(Issue(key, "glossary_missing", "warning",
                                    f"'{term}' should use approved term '{rule['approved']}'"))
            for bad in rule.get("forbidden", []):
                if bad in target:
                    issues.append(Issue(key, "glossary_forbidden", "error",
                                        f"'{term}' translated with forbidden variant '{bad}'"))
    if CJK.search(target):
        for half, full in HALFWIDTH.items():
            # ignore punctuation inside placeholders/numbers/URLs
            cleaned = PLACEHOLDER.sub("", target)
            if half in cleaned:
                issues.append(Issue(key, "halfwidth_punctuation", "warning",
                                    f"use '{full}' instead of '{half}' in Chinese copy"))
                break
    leftover = [w for w in re.findall(r"[A-Za-z]{3,}", PLACEHOLDER.sub("", target))
                if w not in ALLOWED_LATIN]
    if leftover and CJK.search(target):
        issues.append(Issue(key, "leftover_english", "warning",
                            f"possible untranslated words: {sorted(set(leftover))}"))
    if len(source) >= 20 and len(target) > len(source) * 1.6:
        issues.append(Issue(key, "length_expansion", "warning",
                            f"target {len(target)} chars vs source {len(source)}; check UI fit"))
    return issues


def audit(source: dict[str, str], target: dict[str, str],
          glossary: dict[str, dict]) -> dict:
    issues: list[Issue] = []
    for key in sorted(source):
        issues += check_pair(key, source[key], target.get(key), glossary)
    for key in sorted(set(target) - set(source)):
        issues.append(Issue(key, "extra_key", "warning", "key not in source file"))
    errors = sum(1 for i in issues if i.severity == "error")
    return {
        "keys_checked": len(source),
        "issues": len(issues),
        "errors": errors,
        "warnings": len(issues) - errors,
        "clean_keys": len(source) - len({i.key for i in issues if i.key in source}),
        "details": [asdict(i) for i in issues],
    }


def run(base: str | Path) -> dict:
    base = Path(base)
    load = lambda n: json.loads((base / n).read_text(encoding="utf-8"))  # noqa: E731
    return audit(load("en.json"), load("zh.json"), load("glossary.json"))


if __name__ == "__main__":
    base = Path(__file__).resolve().parent.parent / "data"
    print(json.dumps(run(base), ensure_ascii=False, indent=2))
