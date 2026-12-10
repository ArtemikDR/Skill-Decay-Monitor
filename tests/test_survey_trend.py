# =============================================================================
# Модуль: tests/test_survey_trend.py
# Назначение: Проверяет расчёт динамики распространённости и зарплат по годам опроса.
# Входные данные: Тестовые годовые показатели и данные каталога Stack Overflow.
# Выходные данные: Проверки индекса динамики, направления и зарплатных поправок.
# Зависимости: pytest, dashboard.services.survey и src.analytics.survey_trend.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

from math import exp, log, log1p

import pytest

from dashboard.services.survey import survey_catalog
from scripts.evaluate_survey_trend import balanced_accuracy
from src.analytics.survey_trend import direction, salary_baselines, trend


def row(year, share=.1, salary=100, paid=45):
    return {"year": year, "share": share, "mentions": round(share*1000), "answered": 1000,
            "salary": salary, "paid": paid}


def test_constant_share_and_common_pay_growth_is_neutral():
    start = row(2023)
    end = row(2025, salary=121)
    end.update(mentions=50, answered=500)
    result = trend(start, end, log(1.1))
    assert (result["index"], result["status"]) == (.5, "STABLE")


@pytest.mark.parametrize("change,label", [(2,"RISING"), (1,"STABLE"), (.5,"DECLINING")])
def test_usage_direction(change, label):
    result = trend(row(2023), row(2024,.1*change), 0)
    assert result["status"] == label


def test_missing_salary_does_not_generate_index():
    assert trend(row(2023), row(2025,paid=29), 0)["index"] is None


def test_band_symmetry():
    assert direction(log1p(.1)) == direction(-log1p(.1)) == "STABLE"


def test_training_baseline_uses_only_selected_period():
    years = [row(2023),row(2024,salary=110),row(2025,salary=10000)]
    assert exp(salary_baselines([{"category":"A","years":years}],0,1)["A"]) == pytest.approx(1.1)


def test_real_catalog_and_macro_recall():
    catalog = survey_catalog()
    assert len(catalog) == 94
    assert all(0 < r["index"] < 1 and r["method"] == "survey_trend_v2" for r in catalog)
    assert balanced_accuracy(["RISING"]*9+["STABLE"], ["RISING"]*10) == .5
