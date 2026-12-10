# =============================================================================
# Модуль: src/analytics/survey_trend.py
# Назначение: Расчёт динамики распространённости технологий по данным опроса.
# Входные данные: Годовые доли упоминаний и медианные зарплаты разработчиков.
# Выходные данные: Индекс, статус динамики и поясняющие показатели.
# Зависимости: Стандартные математические библиотеки Python.
# Версия: 0.9
# =============================================================================
"""Динамика доли пользователей и относительной зарплаты в одном опросе."""
from math import exp, expm1, isclose, log, log1p, sqrt
from statistics import median
from typing import Any


SHARE_WEIGHT = 0.4
ANNUAL_BAND = 0.10


def comparable(first: dict[str, Any], last: dict[str, Any]) -> bool:
    return last["year"] > first["year"] and all(
        0 < year["mentions"] <= year["answered"]
        and year["paid"] >= 30
        and 0 < year["share"] <= 1
        and year["salary"] > 0
        for year in (first, last)
    )


def salary_baselines(items: list[dict[str, Any]], start: int, stop: int) -> dict[str, float]:
    changes = {}
    for item in items:
        first, last = item["years"][start], item["years"][stop]
        if comparable(first, last):
            annual = log(last["salary"] / first["salary"]) / (last["year"] - first["year"])
            changes.setdefault(item["category"], []).append(annual)
    return {category: median(values) for category, values in changes.items()}


def direction(log_growth: float, band: float = ANNUAL_BAND) -> str:
    limit = log1p(band)
    if isclose(abs(log_growth), limit, abs_tol=1e-12):
        return "STABLE"
    if log_growth > limit:
        return "RISING"
    if log_growth < -limit:
        return "DECLINING"
    return "STABLE"


def trend(first: dict[str, Any], last: dict[str, Any], salary_baseline: float | None,
          weight: float = SHARE_WEIGHT, band: float = ANNUAL_BAND) -> dict[str, Any]:
    if not comparable(first, last) or salary_baseline is None:
        return {"method": "survey_trend_v2", "index": None, "status": "UNKNOWN",
                "share_change_pct": None, "salary_change_pct": None, "signal_annual_pct": None,
                "status_note": "Для сравнения нужны положительные доли и минимум 30 зарплат в каждом сравниваемом году."}
    years = last["year"] - first["year"]
    usage = log(last["share"] / first["share"])
    pay = log(last["salary"] / first["salary"])
    annual = weight * usage / years + (1 - weight) * (pay / years - salary_baseline)
    share_error = sqrt(sum(1 / row["mentions"] - 1 / row["answered"] for row in (first, last)))
    note = "Статус описывает изменение доли и относительной зарплаты в опросе."
    if abs(usage) <= 1.96 * share_error:
        note += " Изменение доли сопоставимо с погрешностью счёта."
    return {
        "method": "survey_trend_v2", "index": round(1 / (1 + exp(annual)), 3),
        "status": direction(annual, band), "signal_annual_pct": round(100 * expm1(annual), 2),
        "share_change_pct": round(100 * expm1(usage), 2),
        "salary_change_pct": round(100 * expm1(pay), 2), "status_note": note,
    }
