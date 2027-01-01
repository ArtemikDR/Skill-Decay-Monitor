from collections import Counter

import pytest

from dashboard.services import forecast, profession


def test_approved_release_and_history():
    assert forecast.CURRENT_VERSION == "v32+"
    assert forecast.CURRENT_SHA == "2f355fccd31c7dc466d37eaa63db4556ba4143641f9eb5361b0bd18c920872b6"
    assert list(forecast.DATA.glob("forecast_*.csv")) == [forecast.CURRENT]
    history = forecast.history()
    assert len(history) == 153
    matrix = Counter((r["observed"], r["predicted"]) for r in history.values())
    assert [matrix[k, k] for k in forecast.LABELS] == [24, 59, 23]
    assert sum(matrix[k, "DECLINING"] for k in ("STABLE", "RISING")) == 12
    profile = profession.analyse([{"name": "PHP Java SQL"}], [{}])
    items = {t["name"]: t for t in profile["technologies"]}
    assert profile["forecast_model"] == "v32+" and items["PHP"]["forecast"] == "STABLE"
    for language in ("PHP", "Java"):
        assert items[language]["backtest"]["predicted"] == items[language]["backtest"]["observed"] == "STABLE"


def test_replacement_by_valid_class_still_invalidates_release(tmp_path, monkeypatch):
    file = tmp_path / "altered.csv"
    file.write_bytes(forecast.CURRENT.read_bytes().replace(b",STABLE,0", b",RISING,0", 1))
    monkeypatch.setattr(forecast, "CURRENT", file)
    with pytest.raises(ValueError):
        forecast.current()


def test_guard_checks_both_years_and_protects_alerts():
    pytest.importorskip("sklearn")
    import pandas as pd
    from ML.forecast_v32_plus import apply
    past = pd.DataFrame(dict(category="Languages", skill="PHP", target_year=[2024, 2025],
                             v32="DECLINING", status="STABLE", observed="STABLE"))
    test = pd.DataFrame(dict(category="Languages", skill=["A", "B"], target_year=2026,
                             train_end=2025, v32="DECLINING", status="STABLE", decline_alert=[False, True]))
    assert apply(test, past).status.tolist() == ["STABLE", "DECLINING"]
    assert apply(test, past.assign(observed=["DECLINING", "STABLE"])).status.eq("DECLINING").all()
    for broken in (past.iloc[:1], past.assign(target_year=[2025, 2026]), pd.concat([past, past])):
        with pytest.raises(ValueError):
            apply(test, broken)
    with pytest.raises(ValueError):
        apply(test.assign(observed="STABLE"), past)
