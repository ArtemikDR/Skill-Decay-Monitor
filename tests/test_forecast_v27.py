# =============================================================================
# Модуль: tests/test_forecast_v27.py
# Назначение: Контроль прогнозов v27–v32, распознавания названий и резервного режима.
# Входные данные: Выпуск 2027, словарь и тестовые примеры объявлений.
# Выходные данные: Проверки локального API, полноты покрытия и неизменности формул.
# Зависимости: pytest, dashboard.services, dashboard.app.
# Версия: 1.0
# =============================================================================
from collections import Counter

import pytest

from dashboard.app import app, client
from dashboard.services import forecast, profession


def profile(text="", tags=()):
    return profession.analyse([{"name": text, "key_skills": [{"name": t} for t in tags]}], [{}])


def test_every_name_and_alias_maps_to_exactly_one_canonical_name():
    names, _, _, size = profession.read_vocabulary()
    assert size == len(set(names.values())) == 1331
    assert len(names) == 1554
    result = profile(tags=list(names))
    assert result["total"] == size and result["vocabulary_size"] == size
    assert {t["name"] for t in result["technologies"]} == set(names.values())
    assert all(t["count"] == 1 for t in result["technologies"])
    assert result["matched"] == result["index_count"] == 303


def test_catalog_direction_and_indices():
    rows = forecast.current()
    original = profession.read_catalog()
    import csv
    labels = forecast.directions(original)
    with forecast.CURRENT.with_name("forecast_2027_v28.csv").open(encoding="utf-8-sig") as file:
        previous = {r["skill"]: r for r in csv.DictReader(file)}
    assert Counter(row["status"] for row in rows) == {"DECLINING":64, "STABLE":148, "RISING":91}
    assert len(rows) == 303 and sum(r["category"] == "Platforms" for r in rows) == 54
    for row in rows:
        a, m, l, score = [float(row[k]) for k in profession.FIELDS]
        growth = float(row["momentum_growth_pct"])
        assert m == pytest.approx(min(100,max(0, 50+2.5*growth)), abs=.018)
        assert score == pytest.approx(.01*(100-a) + .99*(100-m), abs=.0051)
        if row["category"] not in forecast.EXTENSION and row["category"] != "Platforms":
            old = original[profession.key(row["skill"])]
            assert a == float(old["adoption_index"]) and l == float(old["loyalty_index"])
            assert labels[row["category"], row["skill"]] == previous[row["skill"]]["status"]


def test_web_and_subscription_use_the_same_table(monkeypatch):
    def search(query, area):
        return {"found": 2, "items": [{"name":"DevOps", "snippet":{"requirement":
            "Docker, docker-compose, K8s, Terraform, Prometheus, Grafana"}},
            {"name":"DevOps", "key_skills":[{"name":"Kubernetes"}]}]}
    monkeypatch.setattr(client, "search_vacancies", search)
    data = app.test_client().get("/api/vacancies?q=DevOps&area=113").json["profession"]
    assert data["forecast_model"] == "v32" and data["momentum_model"] == "v31"
    assert data["catalog_ready"] and data["warning"] is None
    assert (data["total"], data["matched"]) == (5, 3)
    tech = {t["name"]: t for t in data["technologies"]}
    assert tech["Docker"]["count"] == 1 and tech["Kubernetes"]["count"] == 2
    assert tech["Docker"]["decay_index"] == 49.36 and tech["Kubernetes"]["decay_index"] == 49.54
    assert all(tech[name]["report_offer"] for name in tech)
    for name in ("Prometheus", "Grafana"):
        assert not tech[name]["valid"]
        assert tech[name]["forecast"] is tech[name]["decay_index"] is None
    assert data["means"]["decay_index"] == pytest.approx(
        sum(tech[name]["decay_index"] for name in ("Docker", "Kubernetes", "Terraform"))/3)


@pytest.mark.parametrize("text,expected",[
    ("Python3.11 C++20 Java17 GitLab CI/CD", {"Python","C++","Java","GitLab CI","CI/CD"}),
    ("1С:Управление торговлей, 1С:Комплексная автоматизация", {"1С:УТ", "1С:КА"}),
    ("Make less noise, render a sketch, Python42, RDS", set()),
    ("AWS RDS, Amazon RDS", {"Amazon RDS"}),
    ("Разработка на React Native, Next.js и Vue3", {"React Native","Next.js","Vue"}),
    ("Android Studio, RustRover, GoLand", {"Android Studio","RustRover","GoLand"}),
])
def test_ambiguous_names(text, expected):
    assert {t["name"] for t in profile(text)["technologies"]} == expected


def test_forged_numeric_value_rolls_back_whole_release(monkeypatch, tmp_path):
    broken = tmp_path / "v32.csv"
    body = forecast.CURRENT.read_text(encoding="utf-8").replace(",49.54,", ",49.55,", 1)
    broken.write_text(body, encoding="utf-8")
    monkeypatch.setattr(forecast,"CURRENT",broken)
    result = profile("Docker SQL")
    assert result["forecast_model"] == "v25 median1" and result["momentum_model"] == "CatBoost"
    assert not result["catalog_ready"] and result["matched"] == 1
    assert "резервный" in result["warning"]
    assert next(t for t in result["technologies"] if t["name"] == "SQL")["decay_index"] == 51.78


def test_damaged_vocabulary_cannot_trigger_weekly_drops(monkeypatch, tmp_path):
    monkeypatch.setattr(profession, "VOCABULARY", tmp_path/"missing.csv")
    result = profile("Docker SQL")
    assert "словарь" in result["warning"] and not result["catalog_ready"]

def test_platform_release_only_changes_platforms():
    import csv
    with forecast.CURRENT.with_name("forecast_2027_v27.csv").open(encoding="utf-8-sig") as file:
        old = {r["skill"]: r for r in csv.DictReader(file)}
    with forecast.CURRENT.with_name("forecast_2027_v28.csv").open(encoding="utf-8-sig") as file:
        new = {r["skill"]: r for r in csv.DictReader(file)}
    assert len(new) == len(old) == 167 and set(new) == set(old)
    assert [s for s in new if new[s]["status"] != old[s]["status"]] == ["Microsoft Azure"]
    assert new["Microsoft Azure"]["status"] == "DECLINING"
    assert all(r == old[s] for s,r in new.items() if r["category"] != "Platforms")
    assert sum(r["status"] != r["predicted_status"] for r in new.values()) == 42

def test_v29_only_changes_direction_and_leaves_existing_indices_intact():
    import csv
    with forecast.CURRENT.with_name("forecast_2027_v28.csv").open(encoding="utf-8-sig") as file:
        old = {r["skill"]: r for r in csv.DictReader(file)}
    with forecast.CURRENT.with_name("forecast_2027_v29.csv").open(encoding="utf-8-sig") as file:
        new = {r["skill"]: r for r in csv.DictReader(file)}
    assert len(new) == len(old) == 167 and set(new) == set(old)
    assert all(r[k] == old[s][k] for s,r in new.items() for k in r if k != "status")
    changed = {s for s in new if old[s]["status"] != new[s]["status"]}
    assert changed == {"Cockroachdb","Neo4J","Snowflake","Erlang","MicroPython","Ruby on Rails"}
    assert all(old[s]["status"] == "RISING" and new[s]["status"] == "STABLE" for s in changed)
    assert sum(r["status"] != r["predicted_status"] for r in new.values()) == 36
    result = profile("Snowflake, Ruby on Rails, Azure")
    assert {t["name"]:t["forecast"] for t in result["technologies"]} == {
        "Snowflake":"STABLE", "Ruby on Rails":"STABLE", "Azure":"DECLINING"}

@pytest.mark.parametrize("tags,label", [
    (["Java 17", "Java17", "Java"], "Java"),
    (["Python 3.11", "Python3", "Python  3.10"], "Python"),
    (["C++ 17", "C++20", "С++ 17"], "C++"),
    (["Vue 3", "Vue3", "Vue JS"], "Vue"),
])
def test_version_tags_count_once_with_index(tags, label):
    result = profile(tags=tags)
    assert result["total"] == result["matched"] == 1
    assert result["technologies"][0]["name"] == label
    assert result["technologies"][0]["count"] == 1


def test_unknown_versions_are_not_used_as_explicit_indexed_tags():
    result = profile(tags=["Python42", "Python 42", "Java 88"])
    assert result["matched"] == 0 and result["total"] == 3


def test_js_names_do_not_count_javascript_separately():
    text = "Node JS, Next JS, Angular JS, React JS, Nuxt JS, Vue JS, Nest JS, Express JS, Express.js, ExpressJS"
    names = {row["name"] for row in profile(text)["technologies"]}
    assert names == {"Node.js", "Next.js", "AngularJS", "React", "Nuxt.js", "Vue", "NestJS", "Express"}
    assert profile("express доставка")["total"] == 0


@pytest.mark.parametrize("brand", ["Яндекс Go", "Yandex Go", "Яндекс.Go"])
def test_go_brand_does_not_hide_real_programming_language(brand):
    assert profile("Работа курьером в " + brand)["matched"] == 0
    tech = profile("Go-разработчик в " + brand)["technologies"]
    assert [(row["name"], row["count"]) for row in tech] == [("Go", 1)]

def test_v30_preserves_existing_rows_and_identifies_experimental_tools():
    import csv
    with forecast.CURRENT.with_name("forecast_2027_v29.csv").open(encoding="utf-8-sig") as stream:
        with forecast.CURRENT.with_name("forecast_2027_v30.csv").open(encoding="utf-8-sig") as frozen:
            assert tuple(csv.DictReader(stream)) == tuple(csv.DictReader(frozen))[:167]
    counts = Counter(r["category"] for r in forecast.current()[167:285])
    assert counts == {"CodeTest":33, "IDE":29, "EntSearch":15, "KnowMgmt":16, "SecOps":25}
    rows = profile(tags=[r["skill"] for r in forecast.current()])
    assert rows["matched"] == rows["total"] == 303 and rows["catalog_ready"]
    assert sum(t["experimental"] for t in rows["technologies"]) == 136
    sample = profile("Python, pytest, PyCharm, JUnit, Azure Cognitive Search, Atlassian Confluence")
    assert sample["matched"] == sample["total"] == 6
    items = {t["name"]:t for t in sample["technologies"]}
    assert items["PyCharm"]["experimental"] and not items["Python"]["experimental"]
    assert items["pytest"]["decay_index"] == 49.54
    assert items["Azure AI Search"]["valid"] and items["Confluence"]["valid"]
    assert profile("JupyterLab, Postman, SonarQube")["matched"] == 0
