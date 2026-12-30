# =============================================================================
# Модуль: tests/test_guest_mode.py
# Назначение: Проверка бесплатного доступа без профиля и отправки писем.
# Входные данные: Запросы Flask, локальный выпуск прогноза и тестовая выдача hh.ru.
# Выходные данные: Проверки ответов, доступности выпуска и условий запуска.
# Зависимости: pytest, Flask, waitress, dashboard.app, dashboard.public.
# Версия: 1.0
# =============================================================================
import re
import runpy
from unittest.mock import Mock

import pytest

from dashboard import public
from dashboard.app import app, client
from dashboard.services import forecast


@pytest.fixture
def guest(monkeypatch):
    monkeypatch.setitem(app.config, "SDM_PUBLIC", True)
    monkeypatch.setitem(app.extensions, "guest_search", public.GuestSearch())
    monkeypatch.delenv("SDM_PUBLIC_ORIGIN", raising=False)
    monkeypatch.setenv("VEKHA_MAIL_ENABLED", "0")
    monkeypatch.setattr("dashboard.profile.connect", lambda: pytest.fail("Обращение к профилям"))
    monkeypatch.setattr(client, "search_vacancies", Mock(side_effect=AssertionError("Внешний запрос")))
    return app.test_client()


def test_guest_home(guest):
    response = guest.get("/")
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    html = response.get_data(as_text=True)
    assert 'id="profession-input"' in html and 'href="/data/forecast.csv"' in html
    for private in ("account-open", "account-dialog", "account.js", "report-tools", "/service/login"):
        assert private not in html
    policy = response.headers["Content-Security-Policy"]
    nonce = re.search(r'<script nonce="([^"]+)"', html).group(1)
    assert f"'nonce-{nonce}'" in policy and "frame-ancestors 'none'" in policy
    assert nonce not in guest.get("/").headers["Content-Security-Policy"]
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Robots-Tag"] == "noindex"


def test_guest_assets(guest):
    for name, target in (("index.html", "/"), ("privacy.html", "/privacy")):
        response = guest.get("/static/" + name)
        assert response.status_code == 302 and response.location == target
        assert guest.get(target).status_code == 200
    with guest.get("/static/images/vacancy-map-02.webp") as image:
        assert image.status_code == 200 and image.mimetype == "image/webp"


def test_guest_private_routes(guest):
    for path in ("/service", "/service/login", "/api/service/diagnostics", "/api/profile",
                 "/static/js/account.js", "/static/css/account.css"):
        response = guest.get(path)
        assert response.status_code == 404 and "Set-Cookie" not in response.headers
    for path in ("/api/profile/register", "/api/profile/login", "/api/profile/request-code",
                 "/api/profile/reports", "/service/login", "/api/vacancies"):
        response = guest.post(path, json={})
        assert response.status_code == 404 and "Set-Cookie" not in response.headers


def test_guest_search(guest):
    client.search_vacancies.side_effect = None
    client.search_vacancies.return_value = {"items": [{"id": "1", "name": "Python SQL PostgreSQL"}], "found": 1}
    response = guest.get("/api/vacancies", query_string={"q": "Разработчик", "area": "1"})
    client.search_vacancies.assert_called_once_with("Разработчик", "1")
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    assert response.headers["Cache-Control"] == "no-store"
    profile = response.json["profession"]
    assert profile["catalog_ready"] and profile["index_count"] == forecast.CATALOG_SIZE
    assert profile["means"]["decay_index"] >= 0
    assert all("report_offer" not in skill for skill in profile["technologies"])


def test_guest_search_guard(guest, monkeypatch):
    for query in ("name@example.org", "+7 (900) 000-00-00", "https://example.org"):
        assert guest.get("/api/vacancies", query_string={"q": query}).status_code == 400
    url = "/api/vacancies?q=Python"
    assert guest.get(url, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 400
    assert guest.head(url).status_code == 405
    monkeypatch.setattr(app.extensions["guest_search"], "admit", lambda address: False)
    response = guest.get(url)
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
    client.search_vacancies.assert_not_called()


def test_guest_release(guest, monkeypatch):
    ready = guest.get("/readyz")
    assert ready.status_code == 200 and ready.json["status"] == "ready"
    with guest.get("/data/forecast.csv") as download:
        assert download.status_code == 200 and download.mimetype == "text/csv"
        assert download.headers["Content-Disposition"].startswith("attachment;")
        assert download.data == forecast.CURRENT.read_bytes()
    monkeypatch.setattr(forecast, "CURRENT", forecast.CURRENT.with_suffix(".missing"))
    assert guest.get("/healthz").status_code == 200
    assert guest.get("/readyz").status_code == 503
    error = guest.get("/data/forecast.csv")
    assert error.status_code == 503 and error.is_json and ".missing" not in error.get_data(as_text=True)


def test_guest_server(guest, monkeypatch):
    serve, scheduler = Mock(), Mock()
    monkeypatch.setattr(app.logger, "setLevel", Mock())
    monkeypatch.setattr("waitress.serve", serve)
    monkeypatch.setattr("dashboard.services.weekly_reports.start_scheduler", scheduler)
    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "8000")
    monkeypatch.delenv("SDM_TRUSTED_PROXY", raising=False)
    runpy.run_module("serve", run_name="__main__")
    serve.assert_called_once()
    scheduler.assert_not_called()
    monkeypatch.setenv("VEKHA_MAIL_ENABLED", "1")
    with pytest.raises(RuntimeError, match="VEKHA_MAIL_ENABLED"):
        public.validate_hosted(app, "127.0.0.1")
    monkeypatch.setenv("VEKHA_MAIL_ENABLED", "0")
    monkeypatch.delenv("SDM_HTTPS", raising=False)
    with pytest.raises(RuntimeError, match="HTTPS"):
        public.validate_hosted(app, "0.0.0.0")
