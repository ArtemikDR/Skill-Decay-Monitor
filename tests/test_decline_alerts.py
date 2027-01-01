import pytest

from dashboard.services import forecast, profession


def test_strict_alerts():
    assert {row["skill"] for row in forecast.current() if row["decline_alert"] == "1"} == {"Heroku", "Webpack"}


def test_unconfirmed_signal_and_fallback_cannot_trigger_alerts(tmp_path, monkeypatch):
    example = [{"name":"MongoDB Webpack Heroku Python"}]
    result = profession.analyse(example, [{}])
    items = {t["name"]:t for t in result["technologies"]}
    assert items["MongoDB"]["forecast"] == "DECLINING" and not items["MongoDB"]["decline_alert"]
    assert {k for k,t in items.items() if t["decline_alert"]} == {"Heroku","Webpack"}
    monkeypatch.setattr(forecast, "CURRENT", tmp_path/"missing.csv")
    backup = profession.analyse(example, [{}])
    assert not backup["catalog_ready"] and not any(t["decline_alert"] for t in backup["technologies"])


@pytest.fixture()
def example():
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sklearn")
    from ML import signals as model
    row = dict(skill="Example", category="Web", source_year=2025, target_year=2026, status="DECLINING",
               predicted_growth=-.17, relative=-.16, n=4, median=-.2)
    counts = pd.DataFrame([dict(skill="Example", category="Web", source_year=y, loyal=l, answered=1000)
                           for y,l in [(2024,480),(2025,320),(2026,800)]])
    return model, pd.DataFrame([row], index=[12]), counts


@pytest.mark.parametrize("changes", [
    {"predicted_growth":-.10}, {"relative":-.09}, {"relative":float("nan")},
    {"n":0}, {"median":0}, {"median":float("nan")}, {"status":"STABLE"}, {"status":"RISING"},
])
def test_one_missing_condition_prevents_alarm(example, changes):
    model, data, counts = example
    assert model.decline_alerts(2026, data, counts, {}).to_dict() == {12:True}
    assert not model.decline_alerts(2026, data.assign(**changes), counts, {}).any()


def test_no_future_info_or_missing_year_can_trigger_alert(example):
    model, data, counts = example
    future = counts.source_year.eq(2026)
    assert model.decline_alerts(2026, data, counts, {}).equals(
        model.decline_alerts(2026, data, counts[~future], {}))
    for skipped in (2024,2025):
        assert not model.decline_alerts(2026, data, counts[counts.source_year.ne(skipped)], {}).any()
    assert not model.decline_alerts(2026, data, counts.assign(loyal=400), {}).any()
    with pytest.raises(ValueError):
        model.decline_alerts(2027, data, counts, {})


def test_scoring_future_separates_flags_from_all_predictions():
    pd = pytest.importorskip("pandas")
    from scripts.validation_future import evaluate_catalog
    frame = pd.DataFrame(dict(category=["Languages"]*4, skill=list("ABCD"), adoption=[.5]*4,
                               status=["DECLINING"]*3+["STABLE"], growth=[-.2,-.2,0,0],
                               decline_alert=["1","1","0","0"], stable=["STABLE"]*4))
    outcomes = {("Languages",s):dict(adoption=a,mentions=200) for s,a in zip("ABCD",[.3,.51,.28,.4])}
    result = evaluate_catalog(frame, outcomes)["combined"]
    assert result["strict_alerts"] == {"confirmed":1,"false":1,"missed":2}
    assert "v32+" in result["methods"]
