"""Short-drama subtitle post-editing checks (demo, synthetic cues).

Machine-draft subtitles are usually accurate but unreadable: too long
for the cue duration. This checks reading speed (chars/sec), line
length, cue duration, and overlaps -- the mechanical layer of
post-editing -- for draft vs edited text.
"""
import csv
from pathlib import Path

MAX_CPS = 17        # comfortable reading speed ceiling, chars/sec
MAX_LINE = 42       # chars per subtitle line
MIN_DUR, MAX_DUR = 0.8, 7.0


def load(path=None):
    path = Path(path) if path else Path(__file__).resolve().parent.parent / "samples" / "cues.csv"
    rows = list(csv.DictReader(path.open()))
    for r in rows:
        r["start"] = float(r["start"]); r["end"] = float(r["end"])
    return rows


def cps(text, start, end):
    dur = end - start
    return len(text) / dur if dur > 0 else float("inf")


def check_cue(row, field):
    issues, text = [], row[field]
    dur = row["end"] - row["start"]
    if dur < MIN_DUR or dur > MAX_DUR:
        issues.append(f"duration {dur:.1f}s outside {MIN_DUR}-{MAX_DUR}s")
    if cps(text, row["start"], row["end"]) > MAX_CPS:
        issues.append(f"reading speed {cps(text, row['start'], row['end']):.1f} cps > {MAX_CPS}")
    if len(text) > MAX_LINE:
        issues.append(f"line length {len(text)} > {MAX_LINE} chars")
    if not text.strip():
        issues.append("empty cue")
    return issues


def check_timing(rows):
    issues = []
    for prev, cur in zip(rows, rows[1:]):
        if cur["start"] < prev["end"]:
            issues.append(f"cue {cur['id']} overlaps cue {prev['id']}")
    return issues


def run():
    rows = load()
    print("timing:", check_timing(rows) or "no overlaps")
    for field in ("en_draft", "en_final", "fil_draft", "fil_final"):
        total = 0
        for r in rows:
            for issue in check_cue(r, field):
                total += 1
                print(f"- cue {r['id']} {field}: {issue}")
        print(f"{field}: {len(rows)} cues, {total} issues")
    return rows


if __name__ == "__main__":
    run()
