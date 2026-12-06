"""Динамика доли пользователей и относительной зарплаты в одном опросе."""
from math import exp, expm1, isclose, log, log1p, sqrt
from statistics import median


SHARE_WEIGHT = 0.4
ANNUAL_BAND = 0.10


def comparable(first, last):
    return last["year"] > first["year"] and all(
        0 < year["mentions"] <= year["answered"]
        and year["paid"] >= 30
        and 0 < year["share"] <= 1
        and year["salary"] > 0
        for year in (first, last)
    )


def salary_baselines(items, start, stop):
    changes = {}
    for item in items:
        first, last = item["years"][start], item["years"][stop]
        if comparable(first, last):
            annual = log(last["salary"] / first["salary"]) / (last["year"] - first["year"])
            changes.setdefault(item["category"], []).append(annual)
    return {category: median(values) for category, values in changes.items()}


def direction(log_growth, band=ANNUAL_BAND):
    limit = log1p(band)
    if isclose(abs(log_growth), limit, abs_tol=1e-12):
        return "STABLE"
    if log_growth > limit:
        return "RISING"
    if log_growth < -limit:
        return "DECLINING"
    return "STABLE"


def trend(first, last, salary_baseline, weight=SHARE_WEIGHT, band=ANNUAL_BAND):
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
