# =============================================================================
# Модуль: tests/test_forecast_results.py
# Назначение: Сверка индекса по синонимам и проверка независимости ретроспективы.
# Входные данные: Выпуск 2027 и небольшие тестовые фрагменты вакансий.
# Выходные данные: Проверки основного API без обращения к hh.ru.
# Зависимости: pytest, dashboard.app, dashboard.services.
# Версия: 1.0
# =============================================================================
import pytest

from dashboard.app import app, client
from dashboard.services import forecast, profession


@pytest.mark.parametrize("query, expected", [
    ("K8s","Kubernetes"), ("postgres","PostgreSQL"), ("PYTHON3.11","Python"),
    ("Golang","Go"), ("Разработчик Python",None), ("Go-разработчик",None),
])
def test_query_uses_the_same_dictionary_as_vacancies(monkeypatch, query, expected):
    def search(*args):
        return {"found": 1, "items": [{"name": "Kubernetes PostgreSQL Python Go"}]}
    monkeypatch.setattr(client, "search_vacancies", search)
    data = app.test_client().get("/api/vacancies", query_string={"q":query, "area":"113"})
    assert data.status_code == 200
    view = data.json["profession"]
    assert view["query_skill"] == expected
    assert view["matched"] == 4 and view["means"]["decay_index"] is not None


def test_known_query_without_mentions_does_not_invent_a_match():
    view = profession.analyse([{"name":"Python Java SQL"}], [{}], query="K8s")
    assert view["query_skill"] == "Kubernetes" and view["matched"] == view["total"] == 3
    assert not any(t["name"] == view["query_skill"] for t in view["technologies"])


def test_missing_history_is_neither_a_miss_nor_a_new_forecast(monkeypatch, tmp_path):
    before = profession.analyse([{"name":"Python Java SQL"}], [{}])
    monkeypatch.setattr(forecast, "HISTORY", tmp_path/"missing.csv")
    after = profession.analyse([{"name":"Python Java SQL"}], [{}])
    assert before["means"] == after["means"] and after["catalog_ready"]
    assert after["history_year"] is None and after["warning"]
    assert all(t["backtest"] is None for t in after["technologies"])


def test_providers_are_not_given_to_unrelated_products():
    result = profession.analyse([{"name":"OpenAI API, Anthropic Claude, DeepSeek, Qwen, Stack Overflow for Teams"}], [{}])
    assert {t["name"] for t in result["technologies"] if t["provider"]} == {"Qwen","DeepSeek"}
    assert result["matched"] == 3
    assert all(t["experimental"] and t["backtest"] is None for t in result["technologies"] if t["valid"])
