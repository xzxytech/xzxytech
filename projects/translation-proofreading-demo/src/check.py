"""Mechanical consistency checks for translation proofreading (demo).

Catches what a human eye misses across many segments: changed numbers,
lost placeholders, glossary drift. Naturalness stays a human judgment.
"""
import json, re
from pathlib import Path

NUM = re.compile(r"\d+(?:[.,]\d+)?")
PH = re.compile(r"\{\w+\}|%\d*\$?[sd]")


def numbers(text):
    return sorted(NUM.findall(text))


def placeholders(text):
    return sorted(PH.findall(text))


def check_segment(seg, glossary, field="proofread"):
    """Return list of issue strings for one segment's given field."""
    issues, src, tgt = [], seg["source"], seg[field]
    if numbers(src) != numbers(tgt):
        issues.append(f"number_mismatch {numbers(src)} -> {numbers(tgt)}")
    if placeholders(src) != placeholders(tgt):
        issues.append(f"placeholder_mismatch {placeholders(src)} -> {placeholders(tgt)}")
    for term, approved in glossary.get(seg["pair"], {}).items():
        if term.lower() in src.lower() and approved not in tgt:
            issues.append(f"glossary '{term}' should be '{approved}'")
    if not tgt.strip():
        issues.append("empty_target")
    return issues


def run(base=None):
    base = Path(base) if base else Path(__file__).resolve().parent.parent / "samples"
    segs = json.loads((base / "pairs.json").read_text())["segments"]
    gloss = json.loads((base / "glossary.json").read_text())
    for field in ("draft", "proofread"):
        print(f"--- {field} ---")
        total = 0
        for seg in segs:
            for issue in check_segment(seg, gloss, field):
                total += 1
                print(f"- {seg['id']} ({seg['pair']})  {issue}")
        print(f"segments: {len(segs)}   issues: {total}")
    return segs, gloss


if __name__ == "__main__":
    run()
