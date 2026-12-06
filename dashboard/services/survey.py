import csv
from functools import cache
from pathlib import Path

from src.analytics.metrics_calculator import MetricsCalculator

SOURCE = Path(__file__).resolve().parents[2] / "data/results/stackoverflow_annual.csv"


@cache
def survey_catalog():
    groups = {}
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["category"] + "/" + row["skill"]
            item = groups.setdefault(key, {"key": key, "skill": row["skill"], "category": row["category"], "years": []})
            item["years"].append({
                "year": int(row["year"]), "answered": int(row["answered"]),
                "mentions": int(row["mentions"]), "paid": int(row["paid"]),
                "salary": float(row["median_usd"]), "share": float(row["share"]),
            })
    for item in groups.values():
        item["years"].sort(key=lambda row: row["year"])
        first, last = item["years"][0], item["years"][-1]
        growth = round((last["salary"] - first["salary"]) / first["salary"] * 100, 2)
        velocity = round(last["mentions"] / first["mentions"], 2)
        index = MetricsCalculator.index_from_changes(growth, velocity)
        item.update(index=round(index, 2), status=MetricsCalculator._classify_skill(index, growth))
    return list(groups.values())
