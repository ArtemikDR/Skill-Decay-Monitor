import pandas as pd
import pytest

from src.analytics.hh_analyzer import HHAnalyzer
from src.analytics.metrics_calculator import MetricsCalculator


def survey(*periods):
    return pd.DataFrame([
        {"work_year": year, "salary_in_usd": salary if i < n else None,
         "extracted_skills": ["Python"] if i < n else []}
        for year, total, n, salary in periods for i in range(total)
    ])


@pytest.mark.parametrize("second_total,second_count", [(100, 10), (200, 20)])
def test_flat_salary_and_share_are_stable(second_total, second_count):
    calc = MetricsCalculator(survey((2024, 100, 10, 100_000), (2025, second_total, second_count, 100_000)))
    result = calc.calculate_decay_index("Python")
    assert result["decay_index"] == 0.5
    assert result["classification"] == "STABLE"
    assert result["first_share"] == result["last_share"] == 0.1
    assert result["first_count"] == 10 and result["last_count"] == second_count


def test_larger_share_lowers_decay_at_equal_salary():
    calc = MetricsCalculator(survey((2024, 100, 10, 100_000), (2025, 100, 20, 100_000)))
    result = calc.calculate_decay_index("Python")
    assert result["demand_velocity"] == 2
    assert result["decay_index"] < 0.5


@pytest.mark.parametrize("bad_salary", [0, -100, float("inf"), None])
def test_bad_salary_keeps_history_but_cannot_supply_baseline(bad_salary):
    calc = MetricsCalculator(survey((2024, 100, 10, bad_salary), (2025, 100, 10, 100_000)))
    result = calc.get_skill_history("Python")
    assert result["classification"] == "UNKNOWN" and result["decay_index"] is None
    assert result["valid_salary_counts"] == [0, 10]
    assert result["vacancy_counts"] == [10, 10]
    assert calc.analyze_all_skills().iloc[0].skill == "Python"


def test_sparse_endpoint_is_not_used_and_period_is_explicit():
    calc = MetricsCalculator(survey((2023, 100, 1, 200_000), (2024, 100, 10, 100_000),
                                    (2025, 100, 10, 100_000)))
    result = calc.get_skill_history("Python")
    assert result["years"] == [2023, 2024, 2025]
    assert (result["first_year"], result["last_year"]) == (2024, 2025)
    assert result["classification"] == "STABLE"


def test_single_year_and_empty_skill_set_are_displayable():
    calc = MetricsCalculator(survey((2024, 100, 10, 100_000)))
    assert calc.get_skill_history("Python")["classification"] == "UNKNOWN"
    empty = MetricsCalculator(survey((2024, 100, 0, 0))).analyze_all_skills()
    assert empty.empty and "decay_index" in empty.columns


@pytest.mark.parametrize("index, expected", [(0.34, "RISING"), (0.35, "STABLE"),
                                             (0.65, "STABLE"), (0.66, "DECLINING"),
                                             (0.85, "OBSOLETE")])
def test_label_thresholds(index, expected):
    calc = MetricsCalculator(survey((2024, 100, 0, 0)))
    assert calc._classify_skill(index) == expected


def test_hh_ruble_median_and_no_profession_decay_verdict():
    response = {"found": 6, "items": [
        {"salary_range": {"from": 100_000, "to": 200_000, "currency": "RUR"}},
        {"salary": {"from": 100_000, "currency": "RUR"}},
        {"salary": {"to": 4_000, "currency": "USD"}},
        {"salary": {"from": 90_000}},
        {"salary": {"from": 0, "to": -1, "currency": "RUB"}},
        {"salary": {"from": 200, "to": 100, "currency": "RUB"}},
    ]}
    result = HHAnalyzer().analyze_profession_with_verdict(response, "аналитик")
    assert result["median_salary"] == 125_000 and result["salary_sample_size"] == 2
    assert result["processed_count"] == 6
    assert result["vacancies"][2]["Зарплата"] == "до 4,000 USD"
    assert "avg_decay_index" not in result and "classification" not in result


def test_configured_skills_without_mentions_stay_visible():
    calc = MetricsCalculator(survey((2024, 100, 10, 100_000)))
    result = calc.analyze_all_skills(["Python", "SQL"]).set_index("skill")
    assert result.loc["SQL", "classification"] == "UNKNOWN"
    assert result.loc["SQL", "matched_rows"] == 0
    assert "Нет упоминаний" in result.loc["SQL", "reason"]


def test_dashboard_shows_azure_history_without_assigning_index():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "dashboard/app.py"))
    app.run(timeout=20)
    next(field for field in app.text_input if field.label == "Введите навык:").set_value("Azure")
    next(button for button in app.button if "Проанализировать навык" in button.label).click()
    app.run(timeout=20)
    assert not app.exception
    assert any("Недостаточно данных" in metric.value for metric in app.metric
               if metric.label == "Статус")
    assert any(metric.value == "Нет данных" for metric in app.metric if metric.label == "Decay Index")
