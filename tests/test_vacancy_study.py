# =============================================================================
# Модуль: tests/test_vacancy_study.py
# Назначение: Проверяет правила обработки архивных вакансий и сводных показателей спроса.
# Входные данные: Тестовые значения и data/results/vacancy_evidence.json.
# Выходные данные: Проверки интервалов, долей, зарплат и определения направления.
# Зависимости: pytest, json и scripts.study_vacancies.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

import json
from pathlib import Path

from scripts.study_vacancies import direction


def test_status_needs_agreement_between_index_and_demand_interval():
    assert direction(.2, .3, .05) == "Рост"
    assert direction(-.2, -.3, .05) == "Снижение"
    assert direction(.2, .1, .12) == "Нет ясного направления"
    assert direction(.2, -.3, .05) == "Нет ясного направления"


def test_archive_uses_observed_denominators_and_positive_salaries():
    path = Path(__file__).resolve().parents[1] / "data/results/vacancy_evidence.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    assert catalog["records"] >= catalog["tagged"] > 0
    for row in catalog["skills"]:
        for period in (row["early"], row["late"]):
            assert 0 < period["paid"] <= period["count"] <= period["total"]
            assert period["share"] == period["count"] / period["total"]
        assert 0 < row["index"] < 1
