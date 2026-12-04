from pathlib import Path

import pandas as pd
import pytest

from src.analytics.stack_overflow import (
    CATEGORIES, REQUIRED, aggregate_year, benchmark_table, usage_signal, verify_source,
)

ROOT = Path(__file__).resolve().parents[1]


def test_cohort_answer_denominators_and_duplicate_responses(tmp_path):
    a, b = tuple(CATEGORIES)[:2]
    base = dict.fromkeys(REQUIRED)
    base.update(Country="United States of America", MainBranch="I am a developer by profession")
    first = {**base, "ResponseId": 1, a: "Python; Python;SQL", "ConvertedCompYearly": 100000}
    rows = [
        first, first,
        {**base, "ResponseId": 2, a: "SQL", b: "PostgreSQL", "ConvertedCompYearly": -100},
        {**base, "ResponseId": 3, a: "NA"},
        {**base, "ResponseId": 4, a: "Python", "Country": "Canada"},
        {**base, "ResponseId": 5, a: "Python", "MainBranch": "Student"},
    ]
    path = tmp_path / "input.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    records, profile = aggregate_year(path, 2023)
    assert profile == {"all_responses": 6, "cohort_responses": 3, "cohort_with_compensation": 1}
    by_name = {r["skill"]: r for r in records}
    assert (by_name["Python"]["answered"], by_name["Python"]["mentions"], by_name["Python"]["paid"]) == (2, 1, 1)
    assert by_name["Python"]["median_usd"] is None
    assert by_name["PostgreSQL"]["answered"] == 1


def test_published_benchmark_recomputes_to_same_values():
    annual = pd.read_csv(ROOT / "data/results/stackoverflow_annual.csv")
    published = pd.read_csv(ROOT / "data/results/stackoverflow_indices.csv")
    recomputed = benchmark_table(annual).reset_index(drop=True)
    pd.testing.assert_frame_equal(recomputed, published)
    assert len(published) == 94 and published["skill"].nunique() == 94


def test_requires_all_waves_and_salary_coverage():
    annual = pd.read_csv(ROOT / "data/results/stackoverflow_annual.csv")
    history = annual.loc[annual.skill.eq("Python")].copy()
    assert len(benchmark_table(history)) == 1
    assert benchmark_table(history.iloc[:2]).empty
    history.loc[history.year.eq(2024), "paid"] = 29
    assert benchmark_table(history).empty


def test_usage_signal_separates_clear_shifts_and_overlapping_intervals():
    assert usage_signal(500, 1000, 620, 1000) == "Выше в выборке"
    assert usage_signal(620, 1000, 500, 1000) == "Ниже в выборке"
    assert usage_signal(10, 100, 11, 100) == "Интервалы пересекаются"


def test_rejects_unverified_raw_input(tmp_path):
    path = tmp_path / "untrusted.csv"
    path.write_text("imitation")
    with pytest.raises(ValueError, match="SHA-256"):
        verify_source(path, 2024)


def test_offline_benchmark_streamlit(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from unittest.mock import Mock
    import requests

    network = Mock(side_effect=AssertionError("Offline demo must not send requests"))
    monkeypatch.setattr(requests, "get", network)
    app = AppTest.from_file(str(ROOT / "dashboard/app.py")).run(timeout=20)
    assert not app.exception
    values = {x.label: x.value for x in app.metric}
    assert values["Технологий с индексом"] == "94"
    assert values["Экспериментальный DI"] == "0.471"
    network.assert_not_called()
