"""Supplier shortlist scoring for a sourcing research trip (demo).

Ranks synthetic suppliers per category so a buyer with limited days in
Shenzhen/Guangzhou visits the most promising stalls first. Scores are
a triage aid from desktop data only -- they do not verify factory
capacity or product quality.
"""
import csv
from pathlib import Path
from statistics import median


def load(path=None):
    path = Path(path) if path else Path(__file__).resolve().parent.parent / "samples" / "suppliers.csv"
    rows = list(csv.DictReader(path.open()))
    for r in rows:
        r["moq"] = int(r["moq"]); r["lead_days"] = int(r["lead_days"])
        r["price_mid"] = (float(r["price_low_cny"]) + float(r["price_high_cny"])) / 2
    return rows


def score(rows):
    """0-100 visit-priority score within each category."""
    cats = {}
    for r in rows:
        cats.setdefault(r["category"], []).append(r)
    for group in cats.values():
        med_price = median(r["price_mid"] for r in group)
        for r in group:
            price_pts = 40 * min(1.0, med_price / r["price_mid"]) if r["price_mid"] else 0
            moq_pts = 25 if r["moq"] <= 100 else 15 if r["moq"] <= 200 else 5
            lead_pts = 20 if r["lead_days"] <= 7 else 12 if r["lead_days"] <= 11 else 5
            city_pts = 15 if r["city"] in ("Shenzhen", "Guangzhou") else 5
            r["score"] = round(price_pts + moq_pts + lead_pts + city_pts, 1)
            r["visit"] = "priority" if r["score"] >= 75 else "if time" if r["score"] >= 55 else "skip"
    return sorted(rows, key=lambda r: (r["category"], -r["score"]))


def run():
    rows = score(load())
    print(f"{'supplier':26} {'category':16} {'city':10} {'MOQ':>4} {'mid CNY':>8} {'lead':>5} {'score':>6}  visit")
    for r in rows:
        print(f"{r['supplier']:26} {r['category']:16} {r['city']:10} {r['moq']:>4} "
              f"{r['price_mid']:>8.2f} {r['lead_days']:>4}d {r['score']:>6}  {r['visit']}")
    print("\nDesktop triage only: scores do not verify factory capacity or QC.")
    return rows


if __name__ == "__main__":
    run()
