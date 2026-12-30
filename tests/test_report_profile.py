# =============================================================================
# Модуль: tests/test_report_profile.py
# Назначение: Проверяет адрес отчёта, подтверждение почты и выбор навыков по регионам.
# Входные данные: Тестовые HTTP-запросы, временная база и локальные ответы почты и hh.ru.
# Выходные данные: Проверки привязки данных к профилю, срока кода и состава отчёта.
# Зависимости: pytest, Flask, dashboard.app, dashboard.services.accounts и report_mail.
# Версия: 1.0
# =============================================================================
import re
from contextlib import closing
from time import time

import pytest

from dashboard.app import app, client
from dashboard.services import report_mail
from dashboard.services.accounts import connect, digest

PASSWORD = "local report test password"


@pytest.fixture
def inbox(tmp_path, monkeypatch):
    monkeypatch.setenv("SDM_PROFILE_DIR", str(tmp_path))
    messages = []
    monkeypatch.setattr(report_mail, "enabled", lambda: True)
    monkeypatch.setattr(report_mail, "send", lambda to, subject, body: messages.append((to, body)))

    def search(query, area):
        return {"found": 1, "items": [{"name": query, "key_skills": [{"name": "SQL"}, {"name": "Python"}]}]}

    monkeypatch.setattr(client, "search_vacancies", search)
    return messages


def post(visitor, route, **data):
    csrf = visitor.get("/api/profile").json["csrf"]
    return visitor.post("/api/profile/" + route, json=data, headers={"X-CSRF-Token": csrf})


def register(name="reader", email="reader@example.org"):
    visitor = app.test_client()
    result = post(visitor, "register", login=name, password=PASSWORD, email=email)
    assert result.status_code == 200
    assert result.json["user"]["verified"] is False
    assert result.json["user"]["reports"] == []
    return visitor


def issue_code(visitor, inbox):
    before = len(inbox)
    result = post(visitor, "request-code")
    assert result.status_code == 200
    assert len(inbox) == before + 1
    recipient, body = inbox[-1]
    assert recipient == result.json["user"]["email"]
    code = re.search(r"\b[A-F0-9]{12}\b", body).group()
    assert code not in result.get_data(as_text=True)
    return code


def offers(visitor, area):
    response = visitor.get("/api/vacancies", query_string={"q": "Аналитик", "area": area})
    assert response.status_code == 200
    return {t["name"]: t["report_offer"] for t in response.json["profession"]["technologies"]}


@pytest.mark.parametrize("email", [
    None, "", "без-адреса", "user@example", ".user@example.org", "user..name@example.org",
    "reader@-example.org", "reader@example.org\r\nBcc: other@example.org", ["reader@example.org"],
])
def test_registration_rejects_bad_email(inbox, email):
    visitor = app.test_client()
    assert post(visitor, "register", login="reader", password=PASSWORD, email=email).status_code == 400
    assert visitor.get("/api/profile").json["user"] is None
    assert not inbox


def test_code_once_per_address(inbox):
    visitor = register(email="reader@EXAMPLE.ORG")
    assert not inbox
    code = issue_code(visitor, inbox)
    assert inbox[-1][0] == "reader@example.org"
    with closing(connect()) as db:
        assert db.execute("SELECT code_hash FROM report_contacts").fetchone()[0] == digest(code)
    assert post(visitor, "request-code").status_code == 429
    assert len(inbox) == 1
    other = register("other", "other@example.org")
    assert post(other, "verify", code=code).status_code == 400
    assert post(visitor, "verify", code=code).json["user"]["verified"] is True
    assert post(visitor, "verify", code=code).status_code == 400
    assert post(visitor, "email", email="other@example.org").status_code == 409
    assert post(visitor, "request-code").status_code == 409
    assert len(inbox) == 1


def test_verified_address_is_unique(inbox):
    a = register()
    b = register("second", "READER@example.org")
    assert post(a, "verify", code=issue_code(a, inbox)).status_code == 200
    assert post(b, "verify", code=issue_code(b, inbox)).status_code == 409
    assert b.get("/api/profile").json["user"]["verified"] is False


def test_changed_address_invalidates_code(inbox):
    visitor = register()
    code = issue_code(visitor, inbox)
    assert post(visitor, "email", email="invalid").status_code == 400
    assert post(visitor, "email", email="new@example.org").status_code == 200
    assert post(visitor, "verify", code=code).status_code == 400
    user = visitor.get("/api/profile").json["user"]
    assert user["email"] == "new@example.org" and not user["verified"]


def test_expired_code_is_rejected(inbox, monkeypatch):
    visitor = register()
    code = issue_code(visitor, inbox)
    future = int(time()) + 901
    monkeypatch.setattr("dashboard.profile.time", lambda: future)
    assert post(visitor, "verify", code=code).status_code == 400
    assert visitor.get("/api/profile").json["user"]["verified"] is False


def test_disabled_and_failed_delivery(inbox, monkeypatch):
    visitor = register()
    monkeypatch.setattr(report_mail, "enabled", lambda: False)
    assert post(visitor, "request-code").status_code == 503
    assert not inbox

    def unavailable(*args):
        raise OSError("test mail unavailable")

    monkeypatch.setattr(report_mail, "enabled", lambda: True)
    monkeypatch.setattr(report_mail, "send", unavailable)
    assert post(visitor, "request-code").status_code == 503
    with closing(connect()) as db:
        row = db.execute("SELECT code_hash,verified_at FROM report_contacts").fetchone()
        assert tuple(row) == (None, None)


def test_report_routes_require_session_and_csrf(inbox):
    visitor = app.test_client()
    routes = ("email", "request-code", "verify", "reports")
    for route in routes:
        assert post(visitor, route).status_code == 401
    visitor = register()
    for route in routes:
        assert visitor.post("/api/profile/" + route, json={}).status_code == 403
    assert post(visitor, "reports", query="Аналитик", area="1", skill="SQL").status_code == 400
    assert post(visitor, "reports", offer="invalid").status_code == 400
    assert not inbox


def test_report_selection_persists_without_sending_to_unverified_address(inbox):
    a, b = register(), register("other", "other@example.org")
    moscow, petersburg = offers(a, "1"), offers(a, "2")
    for token in (moscow["SQL"], moscow["SQL"], moscow["Python"], petersburg["SQL"]):
        response = post(a, "reports", offer=token)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
    selected = response.json["user"]["reports"]
    assert [(s["query"], s["area"], s["skill"]) for s in selected] == [
        ("Аналитик", "1", "SQL"), ("Аналитик", "1", "Python"), ("Аналитик", "2", "SQL")
    ]
    assert not response.json["user"]["verified"]
    assert not inbox
    first = selected[0]["id"]
    assert post(b, "reports", remove=first).json["user"]["reports"] == []
    assert post(a, "logout").json["user"] is None
    assert post(a, "login", login="reader", password=PASSWORD).json["user"]["reports"] == selected
    assert post(a, "reports", remove=first).json["user"]["reports"] == selected[1:]
    assert post(a, "reports", remove=True).status_code == 400
