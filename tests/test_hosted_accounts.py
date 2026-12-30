"""Public accounts are opt-in and separate from the owner's admin panel."""
import re
from contextlib import closing
from unittest.mock import Mock

import pytest

from dashboard.app import app, client
from dashboard import public
from dashboard.services import report_mail, weekly_reports
from dashboard.services.accounts import connect
from scripts.preview_weekly_email import example

PASSWORD = "a local hosted test password"


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "SDM_PUBLIC", True)
    monkeypatch.setitem(app.config, "SDM_PUBLIC_ACCOUNTS", True)
    monkeypatch.setitem(app.extensions, "guest_search", public.GuestSearch())
    monkeypatch.setenv("SDM_PUBLIC_ORIGIN", "https://example.org")
    monkeypatch.setenv("SDM_YANDEX_VERIFICATION", "abcdef123456")
    monkeypatch.setenv("SDM_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("VEKHA_MAIL_ENABLED", "0")
    monkeypatch.delenv("SDM_HTTPS", raising=False)
    monkeypatch.setattr(report_mail, "enabled", lambda: True)
    sender = Mock()
    monkeypatch.setattr(report_mail, "send", sender)
    monkeypatch.setattr(client, "search_vacancies", Mock(return_value={
        "found": 1, "items": [{"id": "test", "name": "Аналитик", "key_skills": [{"name": "SQL"}]}]
    }))
    return app.test_client(), sender


def post(visitor, route, **data):
    csrf = visitor.get("/api/profile").json["csrf"]
    return visitor.post("/api/profile/" + route, json=data, headers={"X-CSRF-Token": csrf})


def test_hosted_opt_in_and_consent(hosted):
    visitor, sender = hosted
    html = visitor.get("/").get_data(as_text=True)
    assert 'id="account-open"' in html and 'data-consent-required="1"' in html
    assert 'name="yandex-verification" content="abcdef123456"' in html
    assert 'href="https://example.org/"' in html
    assert visitor.get("/robots.txt").status_code == 200 and b"Disallow: /api/" in visitor.get("/robots.txt").data
    assert b"https://example.org/" in visitor.get("/sitemap.xml").data
    assert visitor.get("/service/login").status_code == 404
    assert visitor.get("/api/service/diagnostics").status_code == 404
    assert visitor.get("/static/js/account.js").status_code == 200
    assert visitor.get("/api/profile", headers={"Sec-Fetch-Site":"cross-site"}).status_code == 403
    assert visitor.post("/api/profile/register", json={}, headers={"Origin":"https://other.example"}).status_code == 403
    assert post(visitor,"register",login="reader",password=PASSWORD,email="reader@example.org").status_code == 400
    result=post(visitor,"register",login="reader",password=PASSWORD,email="reader@example.org",consent="1")
    assert result.status_code==200 and result.json["user"]["verified"] is False
    assert not sender.called
    with closing(connect()) as db:
        assert db.execute("SELECT COUNT(*) FROM account_consents").fetchone()[0]==1
    assert post(visitor,"request-code").status_code==200
    code=re.search(r"\b[A-F0-9]{12}\b",sender.call_args.args[2]).group()
    assert post(visitor,"verify",code=code).json["user"]["verified"] is True
    search=visitor.get("/api/vacancies?q=Аналитик&area=1").json
    offer=next(t["report_offer"] for t in search["profession"]["technologies"] if t["name"]=="SQL")
    assert post(visitor,"reports",offer=offer).status_code==200
    assert post(visitor,"delete",password="wrong password").status_code==400
    assert post(visitor,"delete",password=PASSWORD).json["user"] is None
    with closing(connect()) as db:
        for table in ("users","sessions","account_consents","report_contacts","report_skills","report_deliveries"):
            assert db.execute("SELECT count(*) FROM "+table).fetchone()[0]==0


def test_preview_is_explicitly_synthetic():
    title,body=example()
    assert title.startswith("Тест:") and "Цифры вымышленные" in body
    assert "72 из 120" in body and "10,00" in body
