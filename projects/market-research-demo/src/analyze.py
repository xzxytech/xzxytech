"""Competitor / market snapshot analysis (demo, synthetic data).

Turns a competitor table into price bands, feature coverage, and
positioning gaps a seller can act on. Demo brands are invented; a
real run cites the source and date for every row.
"""
import csv
from pathlib import Path
from statistics import median


def load(path=None):
    path = Path(path) if path else Path(__file__).resolve().parent.parent / "samples" / "competitors.csv"
    rows = list(csv.DictReader(path.open()))
    for r in rows:
        r["price_usd"] = float(r["price_usd"]); r["rating"] = float(r["rating"])
        r["reviews"] = int(r["reviews"]); r["shipping_days"] = int(r["shipping_days"])
    return rows


def price_bands(rows, edges=(20, 30)):
    bands = {"budget": [], "mid": [], "premium": []}
    for r in rows:
        key = "budget" if r["price_usd"] < edges[0] else "mid" if r["price_usd"] < edges[1] else "premium"
        bands[key].append(r)
    return bands


def feature_coverage(rows, feature):
    return sum(1 for r in rows if r[feature] == "yes"), len(rows)


def gaps(rows):
    """Simple positioning gaps: combos no/few competitors offer."""
    out = []
    mid = price_bands(rows)["mid"]
    if mid and all(r["rating"] < 4.6 for r in mid):
        out.append("mid band ($20-30) has no 4.6+ rated offer")
    fast_budget = [r for r in price_bands(rows)["budget"] if r["shipping_days"] <= 3]
    if not fast_budget:
        out.append("no budget offer ships in <=3 days")
    sub_no_returns = [r for r in rows if r["subscription"] == "yes" and r["free_returns"] == "no"]
    if sub_no_returns:
        out.append(f"{len(sub_no_returns)} subscription offer(s) lack free returns")
    return out


def run():
    rows = load()
    bands = price_bands(rows)
    print(f"competitors: {len(rows)}   median price: ${median(r['price_usd'] for r in rows):.2f}   "
          f"median rating: {median(r['rating'] for r in rows)}")
    for name, group in bands.items():
        if group:
            print(f"{name:8} n={len(group)}  price ${min(r['price_usd'] for r in group):.2f}-"
                  f"${max(r['price_usd'] for r in group):.2f}  avg rating "
                  f"{sum(r['rating'] for r in group)/len(group):.2f}  total reviews "
                  f"{sum(r['reviews'] for r in group)}")
    for f in ("subscription", "free_returns"):
        have, total = feature_coverage(rows, f)
        print(f"{f}: {have}/{total} competitors offer it")
    print("positioning gaps:")
    for g in gaps(rows):
        print(f"- {g}")
    return rows


if __name__ == "__main__":
    run()
