import os
from dashboard.app import app, client
from dashboard.services import pir_activity

def test_pir_feed_anon_and_protected(monkeypatch):
    secret = "test-only-" + "0"*48
    monkeypatch.setenv("PIR_TELEMETRY_KEY",secret)
    monkeypatch.setitem(app.config,"SDM_PUBLIC",True)
    monkeypatch.setitem(app.config,"SDM_PUBLIC_ACCOUNTS",False)
    pir_activity._events.clear()
    def mock(query, area):
        return {"error":"mock HH failure", "error_code":"timeout"}
    monkeypatch.setattr(client,"search_vacancies",mock)
    http=app.test_client()
    assert http.get("/api/pir/activity").status_code==404
    assert http.get("/api/vacancies?q=Разработчик+Rust&area=1").status_code==504
    assert http.get("/api/vacancies?q=Private+Person&area=113").status_code==504
    response=http.get("/api/pir/activity",headers={"Authorization":"Bearer "+secret})
    assert response.status_code==200
    data=response.get_json()
    assert data["requests"]==2
    assert [x["query"] for x in data["events"]]==["Другой запрос","Разработчик Rust"]
    assert all(x["status"]=="error" for x in data["events"])
    assert "Private Person" not in response.get_data(as_text=True)
    assert all(set(x)=={"at","query","region","status","vacancies","cached","duration_ms"} for x in data["events"])
    assert http.get("/api/pir/activity",headers={"Authorization":"Bearer wrong"}).status_code==404
    monkeypatch.delenv("PIR_TELEMETRY_KEY")
    assert http.get("/api/pir/activity",headers={"Authorization":"Bearer "+secret}).status_code==404
