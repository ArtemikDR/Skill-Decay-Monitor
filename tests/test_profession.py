import pytest

from dashboard.services.profession import analyse
from dashboard.app import app, client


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
