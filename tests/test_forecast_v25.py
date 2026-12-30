# =============================================================================
# Модуль: tests/test_forecast_v25.py
# Назначение: Сверка прогноза v25, контроля 2026 года и неизменности индексов.
# Входные данные: Таблицы ML/data, снимок направлений и тестовая выдача вакансий.
# Выходные данные: Проверки модели сайта, резервного режима и воспроизводимости.
# Зависимости: pytest, dashboard.app, dashboard.services.forecast и profession.
# Версия: 1.0
# =============================================================================
import csv
from collections import Counter
from pathlib import Path

import pytest

from dashboard.app import app, client
from dashboard.services import forecast, profession

DATA = Path(__file__).resolve().parents[1] / "ML/data"


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def metrics(truth, predicted):
    labels = forecast.LABELS
    f1 = []
    for label in labels:
        matches = sum(a == b == label for a, b in zip(truth, predicted))
        f1.append(2 * matches / (truth.count(label) + predicted.count(label)))
    return sum(f1) / len(labels)


def test_same_100_records():
    original = rows(DATA / "weighted_test_2026.csv")
    audit = {(r["category"], r["skill"]): r for r in rows(DATA / "v25/reference.csv") if r["year"] == "2026"}
    expected = [audit[r["category"], r["skill"]] for r in original]
    assert len(original) == len(audit) == len({(r["category"], r["skill"]) for r in original}) == 100
    truth = [r["actual_status"] for r in original]
    assert truth == [r["truth"] for r in expected]
    assert metrics(truth, [r["predicted_status"] for r in original]) == pytest.approx(.384478, abs=.000001)
    assert metrics(truth, [r["forecast"] for r in expected]) == pytest.approx(.653760, abs=.000001)
    result = [r["median1"] for r in expected]
    assert metrics(truth, result) == pytest.approx(.675468, abs=.000001)
    assert truth.count("DECLINING") == 25 and result.count("DECLINING") == 26
    assert sum(a == b == "DECLINING" for a, b in zip(result, truth)) == 17


def test_catalog_is_complete_and_matches_median1():
    source = rows(DATA / "sdm_indices_2027.csv")
    keys = [(r["category"], r["skill"]) for r in source]
    forecast_rows = rows(forecast.FILE)
    geo = {(r["category"], r["skill"]): r for r in rows(DATA / "v25/geography.csv") if r["source_year"] == "2026"}
    assert len(keys) == len(geo) == len(forecast_rows) == 113
    assert set(keys) == set(geo) == {(r["category"], r["skill"]) for r in forecast_rows}
    for r in forecast_rows:
        signal = geo[r["category"], r["skill"]]
        n = int(signal["n"])
        diff = (int(r["RISING"]) - int(r["DECLINING"])) / 72
        adjustment = float(signal["median"] or 0) * n / (n + 3)
        score = diff + min(.5, max(-.5, adjustment))
        status = "DECLINING" if score <= -.5 else "RISING" if score >= .5 else "STABLE"
        if abs(diff) >= .5 and r["forecast"] == "STABLE":
            status = "STABLE"
        assert r["status"] == status
    assert Counter(r["status"] for r in forecast_rows) == {"DECLINING": 28, "STABLE": 49, "RISING": 36}


def test_search_uses_v25_but_keeps_momentum(monkeypatch, tmp_path):
    monkeypatch.setattr(forecast, "CURRENT", tmp_path / "missing.csv")
    def search(query, area):
        return {"found": 1, "items": [{"name": "Python MySQL FastAPI Git SQL"}]}
    monkeypatch.setattr(client, "search_vacancies", search)
    res = app.test_client().get("/api/vacancies?q=Python")
    assert res.status_code == 200
    data = res.json["profession"]
    tech = {t["name"]: t for t in data["technologies"]}
    assert data["forecast_model"] == "v25 median1" and data["forecast_year"] == 2027
    assert tech["MySQL"]["forecast"] == "DECLINING" and tech["FastAPI"]["forecast"] == "RISING"
    assert tech["SQL"]["forecast"] == "STABLE" and tech["Git"]["forecast"] is None
    catalog = {r["skill"]: r for r in rows(profession.FILE)}
    for t in tech.values():
        if t["valid"]:
            r = catalog[t["name"]]
            assert t["growth"] == float(r["momentum_growth_pct"])
            assert t["momentum_status"] == r["predicted_status"]
            assert t["decay_index"] == pytest.approx(.01*(100-float(r["adoption_index"])) + .99*(100-float(r["momentum_index"])), abs=.0051)


@pytest.mark.parametrize("damage", ["missing", "year", "duplicate", "mismatch", "votes", "label"])
def test_unusable_release_does_not_mix_models(tmp_path, monkeypatch, damage):
    monkeypatch.setattr(forecast, "CURRENT", tmp_path / "no_v27.csv")
    original = forecast.FILE.read_text(encoding="utf-8").splitlines()
    broken = tmp_path / "test.csv"
    if damage != "missing":
        bad = original.copy()
        changes = {"year": (3, "2024"), "mismatch": (1, "Unknown"), "votes": (4, "101"), "label": (-1, "?")}
        if damage == "duplicate":
            bad.append(original[1])
        else:
            fields = bad[1].split(",")
            index, value = changes[damage]
            fields[index] = value
            bad[1] = ",".join(fields)
        broken.write_text("\n".join(bad), encoding="utf-8")
    monkeypatch.setattr(forecast, "FILE", broken)
    data = profession.analyse([{"name": "MySQL FastAPI Python"}], [{}])
    assert data["forecast_model"] == "CatBoost" and "резервный" in data["warning"]
    assert all(t["forecast"] == t["momentum_status"] for t in data["technologies"])

def test_changed_valid_class_uses_explicit_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(forecast, "CURRENT", tmp_path / "no_v27.csv")
    body = forecast.FILE.read_text(encoding="utf-8")
    changed = body.replace(",DECLINING\n", ",RISING\n", 1)
    assert changed != body
    broken = tmp_path / "tampered.csv"
    broken.write_text(changed, encoding="utf-8")
    monkeypatch.setattr(forecast, "FILE", broken)
    data = profession.analyse([{"name": "Python MySQL FastAPI"}], [{}])
    assert data["forecast_model"] == "CatBoost" and "резервный" in data["warning"]
