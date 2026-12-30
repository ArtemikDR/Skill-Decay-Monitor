# =============================================================================
# Модуль: tests/test_profiles.py
# Назначение: Проверяет регистрацию, вход, сохранение профиля и выход пользователя.
# Входные данные: Тестовые HTTP-запросы и временное хранилище профилей.
# Выходные данные: Проверки изоляции профилей, CSRF-защиты и состояния сессии.
# Зависимости: pytest, dashboard.app, dashboard.services.accounts и dashboard.services.survey.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

import pytest

from dashboard.app import app
from dashboard.services.accounts import DEVELOPER, admit_attempt, connect, digest
from dashboard.services.survey import survey_catalog


@pytest.fixture
def clients(tmp_path, monkeypatch):
    monkeypatch.setenv("SDM_PROFILE_DIR", str(tmp_path))
    return app.test_client(), app.test_client()


def post(client, route, data):
    token = client.get("/api/profile").json["csrf"]
    return client.post("/api/profile/" + route, json=data, headers={"X-CSRF-Token": token})


def test_private_pins_and_logout(clients):
    a, b = clients
    password = "long profile test password"
    key = survey_catalog()[0]["key"]
    assert post(a, "register", {"login": "user_one", "password": password, "email": "user_one@example.org"}).status_code == 200
    result = post(a, "pins", {"key": key, "saved": True})
    assert result.json["pins"] == [key]
    assert result.headers["Cache-Control"] == "no-store"
    assert b.get("/api/profile").json["user"] is None
    assert post(b, "register", {"login": "user_two", "password": password, "email": "user_two@example.org"}).json["pins"] == []
    assert post(b, "pins", {"key": key, "saved": False}).json["pins"] == []
    previous = a.get_cookie("sdm_session").value
    assert post(a, "logout", {}).json["user"] is None
    a.set_cookie("sdm_session", previous)
    assert a.get("/api/profile").json["user"] is None
    assert post(a, "login", {"login": "USER_ONE", "password": password}).json["pins"] == [key]
    assert post(a, "pins", {"key": "absent", "saved": True}).status_code == 400


def test_csrf_and_reserved_name(clients):
    a, _ = clients
    data = {"login": DEVELOPER.upper(), "password": "another long test password"}
    assert a.post("/api/profile/register", json=data).status_code == 403
    assert post(a, "register", data).status_code == 409
    assert post(a, "pins", {"key": "x", "saved": True}).status_code == 401


def test_login_rate_limit(clients):
    a, _ = clients
    db = connect()
    try:
        for _ in range(12):
            assert admit_attempt(db, "name:" + digest("example"), 12)
    finally:
        db.close()
    assert post(a, "login", {"login": "example", "password": "another test password"}).status_code == 429
