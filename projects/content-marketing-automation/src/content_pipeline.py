#!/usr/bin/env python3
"""Content marketing automation demo (self-built, synthetic data only).

Pipeline: source article -> rule/template drafts per platform ->
human review queue (local CSV simulating a Google Sheet) ->
mock schedule records for APPROVED drafts only.

Nothing is ever published. There is no network call and no paid
dependency in this file; the optional LLM slot is a disabled mock.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import date, timedelta
from pathlib import Path

PLATFORMS = ("linkedin", "x_thread", "newsletter")
STATUSES = ("pending", "approved", "rejected")
X_LIMIT = 280
NEWSLETTER_SUBJECT_LIMIT = 50
MIN_SOURCE_CHARS = 200

# Phrases the quality gate flags for a human to look at (own list).
CLICHES = ("game-changer", "unlock the power", "in today's fast-paced",
           "delve into", "revolutionize", "supercharge")

QUEUE_FIELDS = ["draft_id", "source_id", "platform", "title", "draft_text",
                "status", "quality_notes", "reviewer_note",
                "created_at", "scheduled_for"]


@dataclass
class Source:
    id: str
    title: str
    body: str
    audience: str = "general readers"
    tone: str = "direct"
    tags: list = field(default_factory=list)


@dataclass
class Draft:
    draft_id: str
    source_id: str
    platform: str
    title: str
    draft_text: str
    status: str = "pending"
    quality_notes: str = ""
    reviewer_note: str = ""
    created_at: str = ""
    scheduled_for: str = ""


# ---------------------------------------------------------------- atomize
def split_sentences(body: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", body.strip())
    return [p.strip() for p in parts if len(p.strip()) > 15]


def extract_atoms(source: Source, limit: int = 4) -> list[str]:
    """Pick the most reusable sentences: prefer ones with a number or a
    concrete verb, keep original order, never invent facts."""
    sentences = split_sentences(source.body)
    scored = []
    for i, s in enumerate(sentences):
        score = 0
        if re.search(r"\d", s):
            score += 2
        if any(w in s.lower() for w in ("because", "instead", "before",
                                         "after", "check", "measure")):
            score += 1
        scored.append((-score, i, s))
    picked = sorted(scored)[:limit]
    return [s for _, _, s in sorted(picked, key=lambda t: t[1])]


def validate_source(source: Source) -> list[str]:
    errors = []
    if not source.title.strip():
        errors.append("[ERROR_NO_TITLE]")
    if len(source.body.strip()) < MIN_SOURCE_CHARS:
        errors.append("[ERROR_TOO_SHORT]")
    if len(split_sentences(source.body)) < 3:
        errors.append("[ERROR_TOO_FEW_SENTENCES]")
    return errors


# ---------------------------------------------------------------- rewriting
class RuleBasedRewriter:
    """Deterministic template rewriting. Same input -> same draft,
    which makes review and tests reproducible."""

    name = "rule-based (default, zero cost)"

    def linkedin(self, src: Source, atoms: list[str]) -> str:
        bullets = "\n".join(f"- {a}" for a in atoms[:3])
        return (f"{src.title}\n\n"
                f"For {src.audience}, the short version:\n{bullets}\n\n"
                f"Which of these would you test first?")

    def x_thread(self, src: Source, atoms: list[str]) -> str:
        posts = [f"{src.title} — a short thread for {src.audience}:"]
        posts += atoms[:4]
        posts.append("Full notes are in the source article. "
                     "What would you add?")
        numbered = []
        for i, post in enumerate(posts, 1):
            text = f"{i}/{len(posts)} {post}"
            if len(text) > X_LIMIT:  # truncate on a word boundary
                text = text[:X_LIMIT - 1].rsplit(" ", 1)[0] + "…"
            numbered.append(text)
        return "\n\n".join(numbered)

    def newsletter(self, src: Source, atoms: list[str]) -> str:
        subject = src.title
        if len(subject) >= NEWSLETTER_SUBJECT_LIMIT:
            subject = subject[:NEWSLETTER_SUBJECT_LIMIT - 1].rsplit(" ", 1)[0]
        bullets = "\n".join(f"* {a}" for a in atoms[:3])
        return (f"Subject: {subject}\n\n"
                f"Hi — one idea worth your time this week:\n{bullets}\n\n"
                f"Reply and tell me which point you disagree with.")

    def draft(self, platform: str, src: Source, atoms: list[str]) -> str:
        return getattr(self, platform)(src, atoms)


class OptionalLLMRewriter:
    """Slot for a real LLM in a client build. Disabled in this demo:
    no API key, no network, no cost. Enabling it is a deliberate,
    reviewed change — never a silent fallback."""

    name = "optional LLM slot (disabled mock)"

    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def draft(self, platform: str, src: Source, atoms: list[str]) -> str:
        if not self.enabled:
            raise RuntimeError(
                "LLM slot is disabled in this demo; use RuleBasedRewriter "
                "or wire a provider explicitly in a client build.")
        raise RuntimeError("No provider is wired in this demo.")


# ---------------------------------------------------------------- quality
def quality_check(platform: str, text: str) -> list[str]:
    notes = []
    low = text.lower()
    for phrase in CLICHES:
        if phrase in low:
            notes.append(f"[QUALITY_NOTE] cliche: {phrase}")
    if platform == "x_thread":
        for post in text.split("\n\n"):
            if len(post) > X_LIMIT:
                notes.append("[QUALITY_NOTE] x post over 280 chars")
    if platform == "newsletter":
        subject = text.splitlines()[0].removeprefix("Subject: ")
        if len(subject) >= NEWSLETTER_SUBJECT_LIMIT:
            notes.append("[QUALITY_NOTE] subject line too long")
    if not text.strip():
        notes.append("[QUALITY_NOTE] empty draft")
    return notes


def generate_drafts(sources: list[Source], created_at: str,
                    rewriter=None) -> tuple[list[Draft], list[str]]:
    rewriter = rewriter or RuleBasedRewriter()
    drafts, errors = [], []
    for src in sources:
        problems = validate_source(src)
        if problems:
            errors.append(f"{src.id}: {' '.join(problems)}")
            continue
        atoms = extract_atoms(src)
        texts = {}
        for platform in PLATFORMS:
            text = rewriter.draft(platform, src, atoms)
            texts[platform] = text
            notes = quality_check(platform, text)
            drafts.append(Draft(
                draft_id=f"{src.id}-{platform}", source_id=src.id,
                platform=platform, title=src.title, draft_text=text,
                quality_notes="; ".join(notes), created_at=created_at))
        # Same text on every platform is a repurposing failure, flag it.
        if len(set(texts.values())) < len(texts):
            errors.append(f"{src.id}: [QUALITY_NOTE] duplicate draft text "
                          "across platforms")
    return drafts, errors


# ---------------------------------------------------------------- queue CSV
def save_queue(drafts: list[Draft], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=QUEUE_FIELDS)
        writer.writeheader()
        for d in drafts:
            writer.writerow(asdict(d))


def load_queue(path: Path) -> list[Draft]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    drafts = []
    for row in rows:
        if row["status"] not in STATUSES:
            raise ValueError(f"invalid status {row['status']!r} "
                             f"for {row['draft_id']}")
        drafts.append(Draft(**{k: row.get(k, "") for k in QUEUE_FIELDS}))
    return drafts


def merge_queue(existing: list[Draft], new: list[Draft]) -> list[Draft]:
    """Re-running generation must not duplicate rows or reset a human
    decision: existing draft_ids win."""
    seen = {d.draft_id for d in existing}
    return existing + [d for d in new if d.draft_id not in seen]


def review(drafts: list[Draft], draft_id: str, decision: str,
           note: str = "") -> Draft:
    if decision not in ("approved", "rejected"):
        raise ValueError(f"decision must be approved/rejected, got {decision}")
    for d in drafts:
        if d.draft_id == draft_id:
            if d.status != "pending":
                raise ValueError(
                    f"{draft_id} is already {d.status}; a human decision "
                    "is not silently overwritten")
            d.status = decision
            d.reviewer_note = note
            return d
    raise KeyError(f"unknown draft_id: {draft_id}")


# ---------------------------------------------------------------- scheduling
# One mock slot per platform per day, staggered so the same source does
# not land everywhere at once.
SLOT_TIMES = {"linkedin": "09:00", "x_thread": "12:30",
              "newsletter": "08:00"}


def build_schedule(drafts: list[Draft], start: date) -> tuple[list[dict], dict]:
    approved = [d for d in drafts if d.status == "approved"]
    counts = {s: sum(1 for d in drafts if d.status == s) for s in STATUSES}
    records, per_platform_day = [], {}
    for d in approved:
        offset = per_platform_day.get(d.platform, 0)
        per_platform_day[d.platform] = offset + 1
        when = start + timedelta(days=offset)
        d.scheduled_for = f"{when.isoformat()} {SLOT_TIMES[d.platform]}"
        records.append({
            "draft_id": d.draft_id, "platform": d.platform,
            "title": d.title, "scheduled_for": d.scheduled_for,
            "publish_mode": "mock_disabled",
            "published": False,
            "note": "Schedule record only. Nothing was posted; a human "
                    "publishes, or a reviewed platform API integration "
                    "is added later.",
        })
    return records, counts


# ---------------------------------------------------------------- CLI / demo
def load_sources(path: Path) -> list[Source]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Source(**item) for item in data]


def run_demo(base: Path, out: Path) -> dict:
    sources = load_sources(base / "data" / "source_articles.json")
    created = "2027-01-04"          # fixed date: reproducible demo output
    drafts, errors = generate_drafts(sources, created_at=created)

    # Simulated human review (in real use a person edits the CSV/Sheet):
    # approve 5, reject 1, leave the rest pending on purpose.
    decisions = {
        "src-001-linkedin": ("approved", "clear, ship it"),
        "src-001-x_thread": ("approved", ""),
        "src-002-linkedin": ("approved", ""),
        "src-002-newsletter": ("approved", "subject works"),
        "src-003-x_thread": ("approved", ""),
        "src-003-newsletter": ("rejected", "too close to last week's issue"),
    }
    for draft_id, (decision, note) in decisions.items():
        review(drafts, draft_id, decision, note)

    records, counts = build_schedule(drafts, start=date(2027, 1, 5))
    save_queue(drafts, out / "review_queue.csv")
    out.mkdir(parents=True, exist_ok=True)
    (out / "schedule_mock.json").write_text(
        json.dumps(records, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")

    summary = {"sources": len(sources), "drafts": len(drafts),
               "errors": errors, "status_counts": counts,
               "scheduled_mock": len(records), "published": 0}
    print("Content marketing automation — demo run (synthetic data)")
    print(f"sources={summary['sources']} drafts={summary['drafts']} "
          f"errors={len(errors)}")
    print(f"review queue: pending={counts['pending']} "
          f"approved={counts['approved']} rejected={counts['rejected']}")
    print(f"mock schedule records={len(records)} published=0 "
          "(publishing is disabled by design)")
    for r in records:
        print(f"  {r['scheduled_for']}  {r['platform']:<10} {r['draft_id']}")
    print(f"wrote {out / 'review_queue.csv'}")
    print(f"wrote {out / 'schedule_mock.json'}")
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["demo", "generate", "schedule"])
    parser.add_argument("--base", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--out", default=None)
    parser.add_argument("--start", default="2027-01-05",
                        help="first schedule date, YYYY-MM-DD")
    args = parser.parse_args(argv)
    base = Path(args.base)
    out = Path(args.out) if args.out else base / "output"

    if args.command == "demo":
        run_demo(base, out)
    elif args.command == "generate":
        sources = load_sources(base / "data" / "source_articles.json")
        drafts, errors = generate_drafts(sources, created_at="2027-01-04")
        queue = out / "review_queue.csv"
        if queue.exists():  # keep human decisions on re-run
            drafts = merge_queue(load_queue(queue), drafts)
        save_queue(drafts, queue)
        print(f"drafts={len(drafts)} errors={errors} -> {queue}")
        print("Next: a human sets status to approved/rejected in the CSV.")
    else:  # schedule: only approved rows, mock records only
        queue = out / "review_queue.csv"
        drafts = load_queue(queue)
        records, counts = build_schedule(
            drafts, start=date.fromisoformat(args.start))
        save_queue(drafts, queue)
        (out / "schedule_mock.json").write_text(
            json.dumps(records, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        print(f"status_counts={counts} scheduled_mock={len(records)} "
              "published=0 (mock only)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
