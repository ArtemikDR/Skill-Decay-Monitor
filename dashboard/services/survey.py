# =============================================================================
# Модуль: dashboard/services/survey.py
# Назначение: Подготовка каталога технологий по ежегодным опросам разработчиков.
# Входные данные: CSV с годовыми показателями Stack Overflow Developer Survey.
# Выходные данные: Каталог технологий с динамикой доли и зарплат.
# Зависимости: csv, src.analytics.survey_trend.
# Версия: 0.9
# =============================================================================
import csv
from functools import cache
from pathlib import Path
from typing import Any

from src.analytics.survey_trend import salary_baselines, trend

SOURCE = Path(__file__).resolve().parents[2] / "data/results/stackoverflow_annual.csv"


@cache
def survey_catalog() -> list[dict[str, Any]]:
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
    items = list(groups.values())
    baselines = salary_baselines(items, 0, -1)
    for item in items:
        first, last = item["years"][0], item["years"][-1]
        item.update(trend(first, last, baselines.get(item["category"])))
    return items
