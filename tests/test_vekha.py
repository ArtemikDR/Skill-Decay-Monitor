import re
from datetime import datetime
from email import policy
from email.parser import BytesParser
from pathlib import Path

import pytest

from dashboard.app import app, client
from dashboard.services.accounts import connect
from dashboard.services.salary import summary
from dashboard.services.weekly import MOSCOW, run
from dashboard.services.watch_tokens import sign


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    monkeypatch.setenv("SDM_PROFILE_DIR", str(tmp_path))
    return app.test_client(), app.test_client(), tmp_path


def post(user, route, body):
    csrf = user.get("/api/profile").json["csrf"]
    return user.post("/api/profile/" + route, json=body, headers={"X-CSRF-Token": csrf})


def register(user, name="user_one"):
    return post(user, "register", dict(login=name, password="a long test password!", email=name+"@example.invalid"))


def mail(path: Path):
    return BytesParser(policy=policy.default).parsebytes(path.read_bytes())


def test_registration_email_required(accounts):
    a, _, _ = accounts
    assert post(a, "register", dict(login="user_one",password="a long test password!")).status_code == 400
    assert register(a).json["email"] == {"address":"user_one@example.invalid","verified":0}
    assert post(a, "email/code", {}).status_code == 503


def test_verification_and_change(accounts, monkeypatch):
    a, b, root = accounts
    monkeypatch.setenv("VEKHA_MAIL_TEST", "1")
    assert register(a).status_code == 200
    assert register(b, "user_two").status_code == 200
    assert post(a, "email/code", {}).status_code == 200
    message = mail(next((root/"test-outbox").glob("*.eml")))
    code = re.search(r"[0-9]{6}", message.get_body().get_content()).group()
    assert post(b, "email/verify", {"code":code}).status_code == 400
    assert post(a, "email/verify", {"code":code}).json["email"]["verified"] == 1
    assert post(a, "email/verify", {"code":code}).status_code == 400
    assert post(a, "email", {"email":"new@example.invalid"}).json["email"]["verified"] == 0


def test_watch_signed_context_and_isolation(accounts, monkeypatch):
    a, b, _ = accounts
    register(a); register(b,"user_two")
    monkeypatch.setattr(client,"search_vacancies",lambda *_: {"items":[{"name":"Python SQL"}],"found":1})
    tokens=[]
    for area in ["1","2"]:
        result=a.get("/api/vacancies",query_string={"q":"Analyst","area":area}).json
        tokens.append(next(t["watch_token"] for t in result["profession"]["technologies"] if t["name"]=="SQL"))
    assert post(a, "watches", {"token":"fake"}).status_code == 400
    assert post(a, "watches", {"token":tokens[0]}).status_code == 200
    assert post(a, "watches", {"token":tokens[0]}).status_code == 200
    two=post(a,"watches",{"token":tokens[1]}).json["watches"]
    assert {w["area"] for w in two}=={"1","2"}
    assert post(b,"watches/remove",{"id":two[0]["id"]}).json["watches"] == []
    assert len(a.get("/api/profile").json["watches"]) == 2


def test_weekly_comparison_repeat_failure_and_remove(accounts,monkeypatch):
    a, b, root = accounts
    register(a); register(b,"user_two")
    db=connect()
    with db:
        db.execute("UPDATE emails SET verified=1 WHERE user_id=(SELECT id FROM users WHERE login='user_one')")
    db.close()
    with app.app_context():
        t1=sign("Analyst","1","SQL")
        t2=sign("Analyst","1","Python")
    post(a,"watches",{"token":t1})
    watches=post(a,"watches",{"token":t2}).json["watches"]
    post(b,"watches",{"token":t1})
    monkeypatch.setenv("VEKHA_MAIL_TEST","1")
    monkeypatch.setenv("VEKHA_WEEKLY_ENABLED","1")
    class Fake:
        calls=[]
        data={"items":[{"name":"SQL"},{"name":"Python"}],"found":2}
        def search_period(self,q,a,start,end):
            self.calls.append((q,a,start,end))
            return {**self.data, "items":[{**i,"published_at":start} for i in self.data["items"]]}
    source=Fake()
    date=lambda day: datetime(2026,12,day,10,tzinfo=MOSCOW)
    assert run(source,date(14))==1
    assert len(source.calls)==1
    assert source.calls[0][2].startswith("2026-12-07T00:00:00")
    assert source.calls[0][3].startswith("2026-12-14T00:00:00")
    assert run(source,date(14))==0
    assert len(source.calls)==1
    source.data={"items":[{"name":"SQL"},{"name":"SQL"}],"found":2}
    assert run(source,date(21))==1
    second=mail(root/"test-outbox"/"weekly-1-2026-12-14.eml").get_body().get_content()
    assert "+50.0" in second and "-50.0" in second
    source.data={"items":[{"name":"SQL"}],"found":6,"partial_reason":"rate_limit"}
    assert run(source,date(28))==1
    third=mail(root/"test-outbox"/"weekly-1-2026-12-21.eml").get_body().get_content()
    assert "неполная" in third and "Изменение доли" not in third
    for watch in watches:
        post(a,"watches/remove",{"id":watch["id"]})
    assert run(source,datetime(2027,1,4,10,tzinfo=MOSCOW))==0


def test_salary_groups_no_false_median():
    rows=[{"salary":{"from":100,"to":200,"currency":"RUR","gross":False}} for _ in range(3)]
    rows += [{"salary":{"from":400,"currency":"RUR","gross":False}},
             {"salary":{"from":10,"to":20,"currency":"USD","gross":False}},
             {"salary":{"from":100,"to":200,"currency":"RUR","gross":True}},
             {"salary":None}]
    result=summary(rows)
    assert result["without_salary"]==1
    first=result["groups"][0]
    assert first["median"]==150 and first["complete"]==3 and first["one_sided"]==1
    assert all(g["median"] is None for g in result["groups"][1:])

def test_salary_period_not_payment_frequency():
    rows = [{"salary_range":{"from":100,"to":200,"currency":"RUR","gross":False,
                             "mode":{"id":"MONTH"},"frequency":{"id":"DAILY"}}} for _ in range(3)]
    result=summary(rows)
    assert result["groups"][0]["period"]=="MONTH"
    assert result["groups"][0]["median"]==150

def test_short_skill_evidence():
    from dashboard.services.profession import analyse
    rows=[{},{}]
    result=analyse([{"name":"Go to the store C R"}, {"name":"Python разработчик Go",
                     "key_skills":[{"name":"R"}]}], rows)
    assert rows[0]["technologies"] == []
    assert {"Python","Go","R"} <= set(rows[1]["technologies"])
    assert "разработчик" in rows[1]["evidence"]["Go"]
    assert "ключевых навыках" in rows[1]["evidence"]["R"]

def test_observed_ide_not_in_decay_average():
    from dashboard.services.profession import analyse
    rows=[{},{}]
    result=analyse([{"name":"Python в IDE PyCharm, VS Code"},
                    {"name":"Move the cursor to the right"}],rows)
    assert result["indexed_catalog"] == 113
    assert result["observed_catalog"] == 57
    t=next(t for t in result["technologies"] if t["name"]=="PyCharm")
    assert t["observed"]["adoption_share_pct"] == 13.59
    assert t["valid"] is False and t["decay_index"] is None
    assert "Visual Studio Code" in rows[0]["technologies"]
    assert rows[1]["technologies"] == []
    assert result["matched"] == 1 and not result["means"]

def test_cloud_observation_alias_and_ambiguous():
    from dashboard.services.profession import analyse
    rows=[{},{}]
    result=analyse([{"name":"Kubernetes AWS Terraform, Python", "key_skills":[{"name":"Make"}]},
                    {"name":"Make cargo in the railway and poetry"}],rows)
    assert rows[1]["technologies"] == []
    aws=next(t for t in result["technologies"] if t["name"]=="Amazon Web Services (AWS)")
    assert aws["observed"]["adoption_share_pct"] == 42.28
    assert aws["observed"]["observed_change_pp"] == -1.49
    assert not aws["valid"] and aws["decay_index"] is None
    assert "Make" in rows[0]["technologies"]
    assert result["matched"] == 1
