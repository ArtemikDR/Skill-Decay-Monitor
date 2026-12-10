# =============================================================================
# Модуль: tests/test_profession.py
# Назначение: Сверяет профиль профессии и сохранённые индексы с прогнозными данными.
# Входные данные: ML/data/sdm_indices_2027.csv и ML/data/forecast_2027.csv.
# Выходные данные: Проверки состава полей, статусов и формулы Decay Index.
# Зависимости: pytest, csv и dashboard.services.profession.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

import csv

import pytest

from dashboard.services.profession import FILE, WEIGHTS, analyse
from dashboard.app import app, client


def test_csv_matches_saved_forecast():
    with FILE.open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    with FILE.with_name("forecast_2027.csv").open(encoding="utf-8-sig") as stream:
        forecast = {(r["category"], r["skill"]): r for r in csv.DictReader(stream)}
    assert len(rows) == len(forecast)
    for row in rows:
        expected = forecast[row["category"], row["skill"]]
        assert row["predicted_status"] == expected["predicted_status"]
        growth = float(expected["predicted_growth"])
        assert float(row["momentum_growth_pct"]) == pytest.approx(100*growth, abs=.0051)
        assert float(row["momentum_index"]) == pytest.approx(max(0,min(100,50+250*growth)), abs=.0051)
        if row["loyalty_index"]:
            assert float(row["loyalty_index"]) == pytest.approx(100*float(expected["loyalty"]),abs=.0051)
            assert float(row["decay_index"]) == pytest.approx(sum(w*(100-float(row[k])) for k,w in zip(("adoption_index","momentum_index","loyalty_index"),WEIGHTS)),abs=.011)


def test_unique_and_minimum():
    items=[{"snippet":{"requirement":"JS, JavaScript, PostgreSQL и Python"},"key_skills":[{"name":"Postgres"},{"name":"Неизвестный стек"}]},
           {"name":"Python"}]
    result=analyse(items,[{},{}])
    assert (result["matched"],result["total"])==(3,4)
    assert sum(r["count"] for r in result["technologies"])==5
    matched=[t for t in result["technologies"] if t["valid"]]
    assert result["means"]["decay_index"]==pytest.approx(sum(t["decay_index"] for t in matched)/3)
    assert analyse(items[1:],[{}])["means"]=={}


@pytest.mark.parametrize("query,area,skills",[
    ("Python-разработчик","1","Python Django PostgreSQL"),("Frontend-разработчик","2","JS React TypeScript"),
    ("DevOps-инженер","113","Bash Redis Python"),("Повар","113","")])
def test_search(monkeypatch,query,area,skills):
    def search(q,a):
        assert (q,a)==(query,area)
        return {"found":1,"items":[{"name":query,"snippet":{"requirement":skills},"address":{"lat":55.75,"lng":37.62}}]}
    monkeypatch.setattr(client,"search_vacancies",search)
    d=app.test_client().get("/api/vacancies",query_string={"q":query,"area":area}).json
    assert bool(d["profession"]["means"])==bool(skills)
    assert d["vacancies"][0]["latitude"]==55.75


def test_empty(monkeypatch):
    monkeypatch.setattr(client,"search_vacancies",lambda *args:{"found":0,"items":[]})
    assert app.test_client().get("/api/vacancies?q=empty").json["error"]
