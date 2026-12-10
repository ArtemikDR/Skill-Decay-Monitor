# =============================================================================
# Модуль: tests/test_web.py
# Назначение: Проверяет HTTP-ответы сайта при поиске вакансий и частичной выдаче hh.ru.
# Входные данные: Тестовые HTTP-запросы и смоделированные ответы клиента hh.ru.
# Выходные данные: Проверки JSON-ответов API сайта, статуса и информации о задержке.
# Зависимости: dashboard.app и клиентская часть Flask.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

from dashboard.app import app, client


def test_partial_search_reaches_web_page(monkeypatch):
    def search(query, area):
        assert (query, area) == ("Python", "1")
        return {
            "items": [{"id": "1", "name": "Python разработчик"}],
            "found": 200, "partial_reason": "rate_limit",
            "partial_message": "Повторите запрос через 20 сек.", "retry_after": 20,
        }

    monkeypatch.setattr(client, "search_vacancies", search)
    response = app.test_client().get("/api/vacancies", query_string={"q": "Python", "area": "1"})
    assert response.status_code == 200
    assert response.json["processed_count"] == 1
    assert response.json["total_found"] == 200
    assert response.json["partial_reason"] == "rate_limit"
    assert response.json["retry_after"] == 20


def test_rate_limit_without_results(monkeypatch):
    error = {"error": "Слишком частые запросы", "error_code": "rate_limit", "retry_after": 10}
    monkeypatch.setattr(client, "search_vacancies", lambda *_: error)
    response = app.test_client().get("/api/vacancies?q=Python")
    assert response.status_code == 429
    assert response.json == error
