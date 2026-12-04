from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.analytics.hh_analyzer import HHAnalyzer
from src.parsers import hh_api_client as api


def page(items, *, found, pages):
    return SimpleNamespace(
        status_code=200, json=lambda: {"items": items, "found": found, "pages": pages}
    )


def item(vacancy_id):
    return {"id": str(vacancy_id), "name": "Аналитик данных",
            "description": "Умение работать с Python.",
            "key_skills": [{"name": "SQL"}]}


@pytest.fixture
def client(monkeypatch):
    client = api.HHApiClient()
    monkeypatch.setattr(client, "MIN_REQUEST_INTERVAL", 0)
    return client


def test_reads_at_most_20_pages_and_keeps_card_fields(client, monkeypatch):
    def get(_url, **kwargs):
        params = kwargs["params"]
        assert params["per_page"] == 100
        assert params["only_with_salary"] is False
        start = params["page"] * 100
        return page([item(n) for n in range(start, start + 100)], found=3500, pages=35)

    fetch = Mock(side_effect=get)
    monkeypatch.setattr(api.requests, "get", fetch)
    data = client.search_vacancies("аналитик")
    assert fetch.call_count == data["pages_fetched"] == 20
    assert [call.kwargs["params"]["page"] for call in fetch.call_args_list] == list(range(20))
    assert len(data["items"]) == 2000
    assert data["found"] == 3500
    assert data["truncated_by_api"] is True
    stats = HHAnalyzer().analyze_profession_with_verdict(data, "аналитик")
    assert stats["processed_count"] == 2000
    assert {row["Навык"] for row in stats["top_skills"]} == {"Python", "SQL"}


def test_deduplicates_and_reuses_identical_search(client, monkeypatch):
    fetch = Mock(side_effect=[
        page([item(1), item(2)], found=3, pages=2),
        page([item(2), item(3)], found=3, pages=2),
    ])
    monkeypatch.setattr(api.requests, "get", fetch)
    data = client.search_vacancies("аналитик")
    assert [v["id"] for v in data["items"]] == ["1", "2", "3"]
    data["items"].clear()  # Callers cannot mutate the cached result.
    cached = client.search_vacancies(" аналитик ")
    assert len(cached["items"]) == 3 and cached["from_cache"]
    assert fetch.call_count == 2


def test_429_after_first_page_preserves_results_and_blocks_other_searches(client, monkeypatch):
    fetch = Mock(side_effect=[
        page([item(1)], found=250, pages=3),
        SimpleNamespace(status_code=429, headers={"Retry-After": "75"}),
    ])
    monkeypatch.setattr(api.requests, "get", fetch)
    data = client.search_vacancies("аналитик")
    assert [v["id"] for v in data["items"]] == ["1"]
    assert data["partial_reason"] == "rate_limit" and data["retry_after"] == 75
    assert client.search_vacancies("аналитик")["from_cache"]
    assert client.search_vacancies("разработчик")["error_code"] == "rate_limit"
    assert fetch.call_count == 2


def test_429_on_first_page_does_not_retry(client, monkeypatch):
    fetch = Mock(return_value=SimpleNamespace(status_code=429, headers={}))
    monkeypatch.setattr(api.requests, "get", fetch)
    result = client.search_vacancies("аналитик")
    assert result["error_code"] == "rate_limit" and result["retry_after"] == 60
    assert client.search_vacancies("аналитик")["error_code"] == "rate_limit"
    assert fetch.call_count == 1


def test_rate_limit_http_date_is_supported():
    later = datetime.now(timezone.utc) + timedelta(seconds=120)
    assert 115 <= api.HHApiClient._retry_delay(format_datetime(later, usegmt=True)) <= 120


def test_waits_between_pages(client, monkeypatch):
    clock = [10.0]
    starts = []
    monkeypatch.setattr(client, "MIN_REQUEST_INTERVAL", 1.0)
    monkeypatch.setattr(api.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(api.time, "sleep", lambda wait: clock.__setitem__(0, clock[0] + wait))

    def get(_url, **kwargs):
        starts.append(clock[0])
        return page([item(kwargs["params"]["page"])], found=2, pages=2)

    monkeypatch.setattr(api.requests, "get", get)
    data = client.search_vacancies("аналитик")
    assert data["pages_fetched"] == 2
    assert starts == [10.0, 11.0]


def test_empty_search_does_not_go_to_next_page(client, monkeypatch):
    fetch = Mock(return_value=page([], found=0, pages=0))
    monkeypatch.setattr(api.requests, "get", fetch)
    data = client.search_vacancies("очень редкая профессия")
    assert data["items"] == [] and data["partial_reason"] is None
    assert fetch.call_count == 1


def test_timeout_after_a_page_returns_partial_data(client, monkeypatch):
    fetch = Mock(side_effect=[page([item(1)], found=2, pages=2), api.requests.Timeout()])
    monkeypatch.setattr(api.requests, "get", fetch)
    result = client.search_vacancies("аналитик")
    assert result["items"] == [item(1)]
    assert result["partial_reason"] == "timeout"
    assert fetch.call_count == 2


def test_parallel_search_does_not_open_another_request(client, monkeypatch):
    fetch = Mock()
    monkeypatch.setattr(api.requests, "get", fetch)
    with client._search_lock:
        assert client.search_vacancies("аналитик")["error_code"] == "busy"
    fetch.assert_not_called()


def test_dashboard_shows_partial_results_and_remaining_wait(client, monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    fetch = Mock(side_effect=[
        page([item(1)], found=250, pages=3),
        SimpleNamespace(status_code=429, headers={"Retry-After": "75"}),
    ])
    monkeypatch.setattr(api.requests, "get", fetch)
    monkeypatch.setattr(api, "HHApiClient", lambda: client)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "dashboard/app.py"))
    app.run(timeout=20)
    assert not app.exception
    next(field for field in app.text_input if field.label == "Введите профессию или навык:").set_value("аналитик")
    next(field for field in app.selectbox if field.label == "Регион поиска hh.ru").select("Москва")
    next(button for button in app.button if "Анализировать профессию" in button.label).click()
    app.run(timeout=20)
    assert not app.exception
    assert any("только полученная часть" in warning.value and "75 сек." in warning.value
               for warning in app.warning)
    assert any("Обработано вакансий: 1." in caption.value for caption in app.caption)
    assert fetch.call_count == 2
    assert all(call.kwargs["params"]["area"] == "1" for call in fetch.call_args_list)
