# =============================================================================
# Модуль: tests/test_weekly_reports.py
# Назначение: Проверка недельного отчёта, календаря, повторов и источника данных.
# Входные данные: Временная база SQLite, тестовые ответы hh.ru и почтового клиента.
# Выходные данные: Проверки писем без внешних запросов и доставки.
# Зависимости: pytest, dashboard.services.weekly_reports.
# Версия: 1.0
# =============================================================================
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from dashboard.services import forecast
from dashboard.services import weekly_reports as weekly
from dashboard.services.accounts import connect
from src.parsers.hh_api_client import HHApiClient

NOW = int(datetime(2026, 12, 28, 9, tzinfo=weekly.MSK).timestamp())


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    monkeypatch.setenv("SDM_PROFILE_DIR", str(tmp_path))
    monkeypatch.setattr(weekly.report_mail, "enabled", lambda: True)
    sender = Mock()
    monkeypatch.setattr(weekly.report_mail, "send", sender)
    with closing(connect()) as db, db:
        db.execute("INSERT INTO users(id,login,password_hash) VALUES(1,'owner','unused')")
        db.execute("INSERT INTO report_contacts(user_id,email,verified_at) VALUES(1,'owner@example.org',?)",
                   (NOW-600,))
        db.execute("""INSERT INTO report_skills(user_id,query,area,skill,query_key,skill_key,added,last_index)
                      VALUES(1,'Аналитик','1','SQL','аналитик','sql',?,39.45)""", (NOW-600,))
    return sender


def test_window_and_demand(delivery, monkeypatch):
    # При неизменном индексе SQL письмо отражает только динамику вакансий.
    with closing(connect()) as db, db:
        db.execute("UPDATE report_skills SET last_index=49.54")
    windows = []
    first = [{"id": str(i), "name": "Аналитик", "key_skills": [{"name": "SQL"}] if i else []}
             for i in range(2)]

    def get(_url, **kwargs):
        params = kwargs["params"]
        windows.append((params.get("date_from"), params.get("date_to")))
        assert params["area"] == "1"
        return SimpleNamespace(status_code=200, json=lambda: {"items": first, "found": 2, "pages": 1})

    monkeypatch.setattr("src.parsers.hh_api_client.requests.get", get)
    assert weekly.run(NOW-1) == 0
    assert weekly.run(NOW) == 1
    assert weekly.run(NOW+7200) == 0
    assert windows == [("2026-12-21T00:00:00+03:00", "2026-12-27T23:59:59+03:00")]
    address, title, body = delivery.call_args.args
    assert address == "owner@example.org" and "21.12.2026" in title
    assert "Аналитик · Москва" in body and "50,00%" in body and "Decay Index" not in body
    first[0]["key_skills"] = [{"name": "SQL"}]
    assert weekly.run(NOW+weekly.WEEK) == 1
    assert "выросла на 50,00 п. п." in delivery.call_args.args[-1]
    assert "Decay Index" not in delivery.call_args.args[-1]
    HHApiClient().search_vacancies("Аналитик", "1")
    assert windows[-1] == (None, None)


def test_combined_index_change_and_unsubscribe(delivery, monkeypatch):
    with closing(connect()) as db, db:
        db.execute("""INSERT INTO report_skills(user_id,query,area,skill,query_key,skill_key,added)
                      VALUES (1,'Аналитик','1','Python','аналитик','python',?)""", (NOW-300,))
    collect = Mock(return_value={"total": 12, "skills": {"sql": {"count": 3, "valid": True, "decay_index": 35.1}}})
    monkeypatch.setattr(weekly, "sample", collect)
    assert weekly.run(NOW) == 1
    assert collect.call_count == delivery.call_count == 1
    body = delivery.call_args.args[-1]
    assert "снизился с момента добавления с 39,45 до 35,10" in body
    assert "Python — 0 из 12" in body
    with closing(connect()) as db, db:
        db.execute("DELETE FROM report_skills")
    assert weekly.run(NOW+weekly.WEEK) == 0


@pytest.mark.parametrize("data", [{"error": "timeout"}, {"items": []}, {"partial_reason": "budget"},
                                  {"truncated_by_api": True}])
def test_unavailable_week_is_not_zero(delivery, monkeypatch, data):
    monkeypatch.setattr(HHApiClient, "search_vacancies", lambda *args: data)
    assert weekly.run(NOW) == 1
    assert "%" not in delivery.call_args.args[-1]
    with closing(connect()) as db:
        assert db.execute("SELECT last_total FROM report_skills").fetchone()[0] is None


def test_unverified_disabled_and_retry(delivery, monkeypatch):
    collect = Mock(return_value={"total": 2, "skills": {}})
    monkeypatch.setattr(weekly, "sample", collect)
    with closing(connect()) as db, db:
        db.execute("UPDATE report_contacts SET verified_at=NULL")
    assert weekly.run(NOW) == 0 and not collect.called
    with closing(connect()) as db, db:
        db.execute("UPDATE report_contacts SET verified_at=?", (NOW-300,))
    monkeypatch.setattr(weekly.report_mail, "enabled", lambda: False)
    assert weekly.run(NOW) == 0 and not collect.called
    monkeypatch.setattr(weekly.report_mail, "enabled", lambda: True)
    delivery.side_effect = OSError("test")
    assert weekly.run(NOW) == 0
    delivery.side_effect = None
    assert weekly.run(NOW+1800) == 0
    assert weekly.run(NOW+3601) == 1
    assert weekly.run(NOW+7202) == 0
    assert delivery.call_count == 2


def test_unsubscribe_during_collection(delivery, monkeypatch):
    def collect(*args):
        with closing(connect()) as db, db:
            db.execute("DELETE FROM report_skills")
        return {"total": 6, "skills": {}}
    monkeypatch.setattr(weekly, "sample", collect)
    assert not weekly.run(NOW) and not delivery.called

@pytest.mark.parametrize("damage", ["missing", "empty", "truncated", "malformed", "bad_index", "duplicate"])
def test_failed_catalog_preserves_week(delivery, monkeypatch, tmp_path, damage):
    previous = int(weekly.interval(NOW)[0].timestamp()) - weekly.WEEK
    with closing(connect()) as db, db:
        db.execute("UPDATE report_skills SET last_week=?,last_total=1,last_count=1", (previous,))
    monkeypatch.setattr(HHApiClient, "search_vacancies", lambda *args: {"items": [{"snippet": {"requirement": "SQL"}}]})
    lines = forecast.CURRENT.read_text(encoding="utf-8-sig").splitlines()
    path = tmp_path / "indices.csv"
    if damage == "malformed":
        path.write_bytes(b"\xff\x01")
    elif damage != "missing":
        bad = {"empty": [], "truncated": lines[:-1], "duplicate": lines+[lines[1]],
               "bad_index": [lines[0], lines[1].rsplit(",", 1)[0]+",0"] + lines[2:]}[damage]
        path.write_text("\n".join(bad), encoding="utf-8")
    monkeypatch.setattr(forecast, "CURRENT", path)
    assert weekly.run(NOW) == 1
    body = delivery.call_args.args[-1]
    assert "Справочник технологий недоступен" in body and "%" not in body and "снизилась" not in body
    with closing(connect()) as db:
        assert tuple(db.execute("SELECT last_week,last_total,last_count,last_index FROM report_skills").fetchone()) == (previous,1,1,39.45)


def test_absent_legacy_model_keeps_weekly_count(delivery, monkeypatch, tmp_path):
    monkeypatch.setattr(forecast, "FILE", tmp_path / "missing.csv")
    monkeypatch.setattr(HHApiClient, "search_vacancies", lambda *args: {"items": [{"snippet": {"requirement": "SQL"}}]})
    assert weekly.run(NOW) == 1
    assert "SQL — 1 из 1 вакансий (100,00%)" in delivery.call_args.args[-1]


def test_hosted_scheduler_requires_recorded_consent(delivery, monkeypatch):
    monkeypatch.setattr(weekly, "sample", Mock(return_value={"total": 1, "skills": {}}))
    assert weekly.run(NOW, require_consent=True) == 0
    assert not delivery.called
    with closing(connect()) as db, db:
        db.execute("INSERT INTO account_consents VALUES (1,?,'privacy-v1')", (NOW-600,))
    assert weekly.run(NOW, require_consent=True) == 1
    assert delivery.call_count == 1
