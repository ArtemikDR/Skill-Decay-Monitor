# =============================================================================
# Модуль: scripts/evaluate_survey_trend.py
# Назначение: Сравнение правил определения динамики технологий на отложенных данных.
# Входные данные: Каталог Stack Overflow Developer Survey и варианты формулы.
# Выходные данные: Метрики качества статусов и сравнение порогов.
# Зависимости: dashboard.services.survey, src.analytics.metrics_calculator.
# Версия: 0.9
# =============================================================================
"""Из корня проекта: python -m scripts.evaluate_survey_trend"""
from collections import Counter
from math import log
from statistics import mean
from collections.abc import Callable, Iterator
from typing import Any

from dashboard.services.survey import survey_catalog
from src.analytics.metrics_calculator import MetricsCalculator
from src.analytics.survey_trend import ANNUAL_BAND, SHARE_WEIGHT, direction, salary_baselines, trend


def records(items: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    baselines = salary_baselines(items, 0, 1)
    for item in items:
        first, mid, last = item["years"]
        target = direction(log(last["share"] / mid["share"]))
        pay = log(mid["salary"] / first["salary"])
        share = log(mid["share"] / first["share"])
        count_ratio = round(mid["mentions"] / first["mentions"], 2)
        growth = round((mid["salary"] / first["salary"] - 1) * 100, 2)
        old_index = MetricsCalculator.index_from_changes(growth, count_ratio)
        old_label = MetricsCalculator._classify_skill(old_index, growth)
        yield {
            "category": item["category"], "target": target, "share": share, "salary": pay,
            "excess_salary": pay - baselines[item["category"]],
            "old": "DECLINING" if old_label == "OBSOLETE" else old_label,
        }


def balanced_accuracy(truth: list[str], predicted: list[str]) -> float:
    counts = Counter(truth)
    correct = Counter(y for y, p in zip(truth, predicted) if y == p)
    return mean(correct[y] / count for y, count in counts.items())


def evaluate(rows: list[dict[str, Any]], rule: Callable[[dict[str, Any]], str]) -> float:
    return balanced_accuracy([r["target"] for r in rows], [rule(r) for r in rows])


def combined(row: dict[str, Any], weight: float = SHARE_WEIGHT, band: float = ANNUAL_BAND) -> str:
    return direction(weight * row["share"] + (1 - weight) * row["excess_salary"], band)


def main() -> None:
    items = survey_catalog()
    rows = list(records(items))
    models = {
        "Постоянный статус": lambda r: "STABLE",
        "Изначальная формула": lambda r: r["old"],
        "Только доля": lambda r: direction(r["share"]),
        "Только относительная зарплата": lambda r: direction(r["excess_salary"]),
        "Доля + номинальная зарплата": lambda r: direction(.4*r["share"] + .6*r["salary"]),
        "Доля + относительная зарплата": combined,
    }
    print("Целевые статусы", Counter(r["target"] for r in rows))
    for name, model in models.items():
        print(name, round(evaluate(rows, model), 3))
    weights = (.25, .4, .5, .6, .75)
    for weight in weights:
        print("Вес доли", weight, round(evaluate(rows, lambda r: combined(r, weight)), 3))
    heldout_predictions, truth = [], []
    for category in sorted({r["category"] for r in rows}):
        train = [r for r in rows if r["category"] != category]
        test = [r for r in rows if r["category"] == category]
        weight = max(weights, key=lambda w: (evaluate(train, lambda r: combined(r,w)), -abs(w-SHARE_WEIGHT)))
        truth.extend(r["target"] for r in test)
        heldout_predictions.extend(combined(r,weight) for r in test)
        print(category, len(test), "выбранный вес доли", weight)
    print("Отложенные категории вместе", round(balanced_accuracy(truth, heldout_predictions),3))
    baselines = salary_baselines(items, 0, -1)
    for band in (.05, .1, .15):
        counts = Counter(trend(i["years"][0], i["years"][-1], baselines[i["category"]], band=band)["status"] for i in items)
        print("Порог", band, counts)
    for item in items:
        if item["skill"] in {"Supabase", "Python", "Delphi"}:
            print(item["skill"], item["status"], item["index"], item["signal_annual_pct"],
                  item["share_change_pct"], item["salary_change_pct"])


if __name__ == "__main__":
    main()
