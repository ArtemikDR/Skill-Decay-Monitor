# =============================================================================
# Модуль: tests/test_status_thresholds.py
# Назначение: Сравнивает варианты порогов статусов с последующей динамикой технологий.
# Входные данные: Исторические ряды из каталога Stack Overflow и настройки порогов.
# Выходные данные: Проверки воспроизводимости классификации и качества порогов.
# Зависимости: pytest, dashboard.services.survey и src.analytics.metrics_calculator.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

"""Запуск отчёта: python -m pytest -q -s tests/test_status_thresholds.py.

Индекс за 2023–2024 сравнивается с изменением доли в 2024–2025.
Условные ориентиры: рост доли более 10%, стабильность ±10%,
снижение на 10–25% и более сильное снижение. Последнее не доказывает
устаревание технологии. Граница роста зарплаты +15% сохранена.
"""
from collections import Counter
from itertools import product
from statistics import mean

from dashboard.services.survey import survey_catalog
from src.analytics.metrics_calculator import MetricsCalculator


def observations():
    for item in survey_catalog():
        first, middle, last = item["years"]
        growth = round((middle["salary"] / first["salary"] - 1) * 100, 2)
        velocity = round(middle["mentions"] / first["mentions"], 2)
        index = MetricsCalculator.index_from_changes(growth, velocity)
        change = last["share"] / middle["share"] - 1
        target = 0 if change > .10 else 1 if change >= -.10 else 2 if change >= -.25 else 3
        yield item["category"], index, growth, target


def predict(index, growth, bounds):
    rising, stable, declining = bounds
    if index < rising and growth > 15:
        return 0
    if index < stable:
        return 1
    return 2 if index < declining else 3


def score(rows, bounds):
    totals = Counter()
    hits = Counter()
    for _, index, growth, target in rows:
        totals[target] += 1
        hits[target] += predict(index, growth, bounds) == target
    return mean(hits[label] / size for label, size in totals.items())


BASE = (.2, .4, .7)
GRID = list(product((.2, .35, .45, .55, .65), (.4, .5, .6, .65, .7, .75), (.65, .7, .75, .8, .85)))
GRID = [bounds for bounds in GRID if bounds[0] < bounds[1] < bounds[2]]


def select_bounds(rows):
    return max(GRID, key=lambda b: (score(rows, b), -sum(abs(x-y) for x,y in zip(BASE,b))))


def test_candidate_thresholds():
    rows = list(observations())
    assert len(rows) == 94
    baseline = score(rows, BASE)
    candidate = select_bounds(rows)
    print("Все навыки: текущие", BASE, round(baseline, 3),
          "лучшие в сетке", candidate, round(score(rows, candidate), 3))
    for category in sorted({r[0] for r in rows}):
        training = [r for r in rows if r[0] != category]
        held_out = [r for r in rows if r[0] == category]
        bounds = select_bounds(training)
        print(category, "n =", len(held_out), "границы", bounds,
              "оценка на отложенной категории: текущие / подобранные",
              round(score(held_out, BASE), 3), round(score(held_out, bounds), 3))
    assert baseline <= score(rows, candidate) <= 1


def test_experiment_reproduces_current_statuses():
    labels = ["RISING", "STABLE", "DECLINING", "OBSOLETE"]
    for _, index, growth, _ in observations():
        assert labels[predict(index, growth, BASE)] == MetricsCalculator._classify_skill(index, growth)
