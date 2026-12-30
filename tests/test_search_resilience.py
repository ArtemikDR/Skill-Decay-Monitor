# =============================================================================
# Модуль: tests/test_search_resilience.py
# Назначение: Проверка восстановления выдачи после временных ошибок hh.ru.
# Входные данные: Локальные ответы API и управляемое время.
# Выходные данные: Проверки состава выборки, повторных запросов и срока кэша.
# Зависимости: pytest, dashboard.app и src.parsers.hh_api_client.
# Версия: 0.9
# =============================================================================

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dashboard import app as web
from src.parsers import hh_api_client as api


def page(*ids: int, found: int = 3, pages: int = 2) -> SimpleNamespace:
    items = [{"id": str(i), "name": f"Python {i}"} for i in ids]
    return SimpleNamespace(status_code=200, json=lambda: dict(items=items, found=found, pages=pages))


@pytest.fixture
def search(monkeypatch):
    client = api.HHApiClient()
    clock = [100.0]
    http = Mock()
    monkeypatch.setattr(api.requests, "get", http)
    monkeypatch.setattr(api, "time", SimpleNamespace(
        monotonic=lambda: clock[0], sleep=lambda delay: clock.__setitem__(0, clock[0] + delay)
    ))
    monkeypatch.setattr(web, "client", client)
    return client, clock, http


@pytest.mark.parametrize("failure,reason", [
    (api.requests.Timeout(), "timeout"),
    (api.requests.ConnectionError(), "connection"),
    (SimpleNamespace(status_code=503), "server"),
])
def test_repeat_after_interruption_only_fetches_missing_page(search, failure, reason):
    client, clock, http = search
    http.side_effect = [page(1, 2), failure, page(2, 3)]
    partial = client.search_vacancies("Python")
    assert partial["partial_reason"] == reason
    assert partial["retry_after"] == 15
    partial["items"][0]["id"] = "changed"
    clock[0] += 12
    cached = client.search_vacancies("Python")
    assert cached["retry_after"] == 3 and "3 сек." in cached["partial_message"]
    assert cached["from_cache"]
    clock[0] += 3
    result = client.search_vacancies("Python")
    assert [c.kwargs["params"]["page"] for c in http.call_args_list] == [0, 1, 1]
    assert [v["id"] for v in result["items"]] == ["1", "2", "3"]
    assert result["sample_started_at"] == partial["sample_started_at"]
    assert result["reused_pages"] == 1 and result["pages_fetched"] == 2
    assert not result["from_cache"] and not result["partial_reason"]


def test_repeated_outages_do_not_extend_maximum_age(search):
    client, clock, http = search
    http.side_effect = [page(1), api.requests.Timeout(), api.requests.Timeout(),
                        page(4, 5, 6, pages=1)]
    client.search_vacancies("Python")
    clock[0] = 217.0
    assert client.search_vacancies("Python")["retry_after"] == 3
    clock[0] = 220.0
    result = client.search_vacancies("Python")
    assert result["reused_pages"] == 0
    assert [x["id"] for x in result["items"]] == ["4", "5", "6"]


def test_rate_limit_is_observed_during_resume(search):
    client, clock, http = search
    http.side_effect = [page(1), SimpleNamespace(status_code=429, headers={"Retry-After": "45"}),
                        page(2, 3)]
    client.search_vacancies("Python")
    clock[0] += 20
    limited = client.search_vacancies("Python")
    assert limited["retry_after"] == 25 and http.call_count == 2
    assert "25 сек." in limited["partial_message"]
    clock[0] += 25
    assert len(client.search_vacancies("Python")["items"]) == 3
    assert http.call_count == 3


def test_cache_available_while_another_search_runs(search):
    client, _, http = search
    http.return_value = page(1, 2, 3, pages=1)
    client.search_vacancies("Python", "1")
    with client._search_lock:
        assert client.search_vacancies("Python", "1")["from_cache"]
        assert client.search_vacancies("Python", "2")["error_code"] == "busy"
    assert http.call_count == 1


def test_duplicate_ids_cannot_silently_hide_missing_data(search):
    client, _, http = search
    http.side_effect = [page(1, 2), page(1, 2)]
    result = client.search_vacancies("Python")
    assert result["partial_reason"] == "incomplete"
    assert len(result["items"]) == 2 and result["found"] == 3


def test_empty_first_page_with_nonzero_total_returns_error(search):
    _, _, http = search
    http.return_value = page()
    response = web.app.test_client().get("/api/vacancies?q=Python")
    assert response.status_code == 502 and response.json["error_code"] == "empty_page"


def test_api_resumes_after_time_budget_without_fetching_page_twice(search, monkeypatch):
    client, clock, http = search
    monkeypatch.setattr(client, "SEARCH_BUDGET", 1.0)
    http.side_effect = [page(1), page(2, 3)]
    browser = web.app.test_client()
    result = browser.get("/api/vacancies?q=Python").json
    assert result["partial_reason"] == "budget" and result["pages_fetched"] == 1
    assert result["processed_count"] == 1 and result["total_found"] == 3
    assert sum(http.call_args.kwargs["timeout"]) <= 1.0
    clock[0] += result["retry_after"]
    complete = browser.get("/api/vacancies?q=Python").json
    assert complete["sample_started_at"] == result["sample_started_at"]
    assert complete["reused_pages"] == 1 and complete["pages_fetched"] == 2
    assert complete["processed_count"] == 3 and http.call_count == 2
    assert complete["partial_reason"] is None


def test_missing_total_cannot_be_treated_as_complete(search):
    client, _, http = search
    http.return_value = SimpleNamespace(status_code=200, json=lambda: {"items": [{"id": "1"}]})
    assert client.search_vacancies("Python")["partial_reason"] == "unknown_total"


def test_api_keeps_retry_after_on_first_page(search):
    _, _, http = search
    http.return_value = SimpleNamespace(status_code=429, headers={"Retry-After": "45"})
    response = web.app.test_client().get("/api/vacancies?q=Python")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "45"


def test_short_rate_limit_does_not_cause_longer_local_wait(search):
    client, clock, http = search
    http.side_effect = [page(1), SimpleNamespace(status_code=429, headers={"Retry-After": "5"}),
                        page(2, 3)]
    result = client.search_vacancies("Python")
    assert result["retry_after"] == 5
    clock[0] += 5
    assert len(client.search_vacancies("Python")["items"]) == 3


def test_timeout_without_a_page_never_pretends_to_have_results(search):
    _, _, http = search
    http.side_effect = api.requests.Timeout()
    response = web.app.test_client().get("/api/vacancies?q=Python")
    assert response.status_code == 504
    assert response.json["error_code"] == "timeout"
    assert "vacancies" not in response.json and http.call_count == 1
