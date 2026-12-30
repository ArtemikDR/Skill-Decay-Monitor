# =============================================================================
# Модуль: tests/test_model_audit.py
# Назначение: Контроль временных границ, отбора наблюдений и числовой ошибки.
# Входные данные: Зафиксированные агрегаты опросов и прогнозы ML/data.
# Выходные данные: Проверки без обучения модели или изменения рабочего каталога.
# Зависимости: pytest, pandas, numpy, requirements-ml.txt.
# Версия: 1.0
# =============================================================================
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")
from ML import forecast_v25 as model
from dashboard.services import forecast
from scripts.validation_future import frozen_site


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_training_cutoff_and_complete_truth(year):
    waves, train, views = model.observations(year)
    assert waves.source_year.max() == train.target_year.max() == year-1
    assert max(month for _, month in views) <= (year-1)*100+11
    all_waves = pd.read_csv(model.SOURCE / "survey.csv")
    issued = waves.loc[waves.source_year == year-1]
    result = model.observed(year, issued, all_waves)
    a, b, c, d = model.SAMPLES[year]
    assert len(issued) == a+c and len(result) == b+d
    assert result.category.eq("Platforms").sum() == d
    ref = pd.read_csv(model.SOURCE / "reference.csv")
    checked = result.merge(ref[ref.year == year], on=model.PAIR, validate="1:1")
    assert len(checked) == b and checked.observed.equals(checked.truth)
    issued = checked.rename(columns={"median1": "status"}).drop(columns=["truth", "year"])
    model.verify_archive(year, issued, ref)
    idx = ref.index[ref.year == year][0]
    with pytest.raises(ValueError):
        model.verify_archive(year, issued, ref.drop(index=idx))
    ref.loc[idx, "truth"] = "unknown"
    with pytest.raises(ValueError):
        model.verify_archive(year, issued, ref)


def test_numeric_growth_and_correct_2027_model():
    saved = pd.read_csv(model.DATA / "weighted_test_2026.csv")
    error = 100*(saved.actual_growth - saved.predicted_growth)
    assert len(saved) == 100
    assert abs(error).mean() == pytest.approx(13.79931747)
    assert np.sqrt((error**2).mean()) == pytest.approx(17.91270367)
    assert (100*abs(saved.actual_growth)).mean() == pytest.approx(11.97259449)
    assert model.RELEASE == forecast.RELEASE
    table = frozen_site(model.DATA / "sdm_indices_2027.csv")
    assert len(table) == 113 and table.site.eq("DECLINING").sum() == 28
    assert table.catboost.eq("DECLINING").sum() == 0


def test_release_guard_preserves_file_on_wrong_class(tmp_path, monkeypatch):
    destination = tmp_path / "snapshot.csv"
    destination.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(model, "OUTPUT", destination)
    changed = pd.read_csv(forecast.FILE)
    changed.loc[0,"status"] = "RISING" if changed.loc[0,"status"] != "RISING" else "STABLE"
    with pytest.raises(ValueError, match="зафиксированной"):
        model.publish_local(changed)
    assert destination.read_text(encoding="utf-8") == "unchanged"

@pytest.mark.parametrize("year", [2024, 2025, 2026, 2027])
def test_v27_cutoffs_and_target_integrity(year):
    from ML import forecast_v27
    train, current, fields = forecast_v27.training_rows(year)
    assert train.source_year.max() == year-2
    assert current.source_year.eq(year-1).all()
    assert not set(fields).intersection({"target", "shift", "adoption_next", "actual_status"})
    assert not current.category.eq("Platforms").any()
    assert "adoption_next" not in current
    assert np.allclose(train.target, np.log(train.adoption_next/train.adoption))
    from ML import forecast_v28
    assert forecast_v27.OUTPUT.name == "forecast_2027_v27.csv"
    from ML import forecast_v29
    assert forecast_v28.OUTPUT.name == "forecast_2027_v28.csv"
    from ML import forecast_v30
    assert forecast_v29.OUTPUT.name == "forecast_2027_v29.csv"
    from ML import forecast_v31
    assert forecast_v30.OUTPUT.name == "forecast_2027_v30.csv"
    from ML import forecast_v32
    assert forecast_v31.OUTPUT.name == "forecast_2027_v31.csv"
    assert forecast_v32.OUTPUT == forecast.CURRENT
    signals = forecast_v28.platform_evidence(year)
    assert signals.source_year.eq(year-1).all()
    assert len(signals) == {2024:23,2025:27,2026:42,2027:56}[year]
    assert set(forecast_v27.DUPLICATES) == {"Nix","Supabase"}

def test_site_priority_is_chosen_before_observing_the_outcome():
    from ML import forecast_v27
    waves = pd.read_csv(model.SOURCE / "survey.csv")
    for year, counts in {2024:(140,134), 2025:(146,101), 2026:(141,132)}.items():
        issued = forecast_v27.site_population(waves[waves.source_year == year-1])
        assert (len(issued), len(model.observed(year, issued, waves))) == counts
    current = forecast_v27.site_population(waves[waves.source_year == 2026])
    assert len(current) == 167
    assert set(map(tuple,current[model.PAIR].values)) == {(r["category"],r["skill"]) for r in forecast.current()
                                                       if r["category"] not in forecast.EXTENSION}

def test_growth_confirmation_excludes_future_and_does_not_change_numeric_predictions():
    from ML import forecast_v29
    issued = pd.DataFrame(dict(source_year=[2026]*6, category=["Web"]*6, skill=list("ABCDEF"),
                               status=["RISING"]*5+["DECLINING"], relative=[.01,.01,.01,.20,.01,-.02],
                               predicted_growth=[.05,.05,.05,.05,.12,-.05]), index=[2,10,11,15,16,19])
    waves = issued[model.KEYS].copy()
    waves["log_mentions"], waves["log_answered"] = np.log1p(100), np.log1p(1000)
    waves["wanted"] = [.15, .16, .15, .15, .15, .15]
    prior = waves.assign(source_year=2025, wanted=[.16,.15,.16,.16,.16,.16])
    history = pd.concat([prior[prior.skill != "C"], waves])
    future = waves.assign(source_year=2027, wanted=.01)
    before = forecast_v29.confirm_growth(2027,issued,history)
    after = forecast_v29.confirm_growth(2027,issued,pd.concat([history,future]).sample(frac=1,random_state=42))
    pd.testing.assert_frame_equal(before,after)
    assert before.status.tolist() == ["STABLE","RISING","RISING","RISING","RISING","DECLINING"]
    pd.testing.assert_frame_equal(before.drop(columns="status"),issued.drop(columns="status"))
    with pytest.raises(ValueError):
        forecast_v29.confirm_growth(2026,issued,history)
    with pytest.raises(ValueError):
        forecast_v29.confirm_growth(2027,issued,history[history.skill != "F"])

@pytest.mark.parametrize("year,expected", [(2024, 134), (2025, 103), (2026, 135)])
def test_comparable_names_do_not_modify_the_initial_set(year, expected):
    from ML.forecast_v27 import site_population
    from scripts.validation_names import RENAMED, reconcile
    waves = pd.read_csv(model.SOURCE / "survey.csv")
    original = waves.copy()
    issued = site_population(waves.loc[waves.source_year.eq(year-1)])
    literal = model.observed(year, issued, waves).set_index(model.PAIR)
    aligned = reconcile(year, issued, waves).set_index(model.PAIR)
    assert len(aligned) == expected
    assert set(aligned.index) - set(literal.index) == {(c, s) for y,c,s in RENAMED if y == year}
    pd.testing.assert_frame_equal(literal, aligned.loc[literal.index])
    pd.testing.assert_frame_equal(waves, original)


def test_comparison_rejects_ambiguous_names_and_keeps_different_questions_apart():
    from scripts.validation_names import reconcile
    cols = model.KEYS + ["adoption"]
    issued = pd.DataFrame([(2025, "Platforms", "Pip", .2), (2025, "Platforms", "Docker", .5)], columns=cols)
    future = pd.DataFrame([(2026, "Platforms", "pip", .2),
                           (2026, "Platforms", "Docker / Docker Compose", .6)], columns=cols)
    assert reconcile(2026, issued, future).skill.tolist() == ["Pip"]
    future.loc[2] = [2026, "Platforms", "Pip", .5]
    with pytest.raises(ValueError, match="неоднозначное"):
        reconcile(2026, issued, future)

def test_retention_confirmation_uses_two_past_waves_only():
    from ML import forecast_v30 as active
    issued = pd.DataFrame(dict(source_year=[2026]*5, category=["Web"]*5, skill=list("ABCDE"),
                               status=["RISING","DECLINING","RISING","STABLE","DECLINING"],
                               predicted_growth=[.2,-.12,.01,.04,-.01]), index=[2,10,11,15,16])
    now = issued[model.KEYS].assign(loyal=[50,150,99,10,5], answered=1000)
    prior = now.assign(source_year=2025, loyal=100).iloc[:-1]
    future = now.assign(source_year=2027, loyal=500)
    history = pd.concat([now, prior],ignore_index=True)
    expected = active.confirm_direction(2027,issued,history)
    actual = active.confirm_direction(2027,issued,pd.concat([history,future]).sample(frac=1, random_state=5))
    pd.testing.assert_frame_equal(actual,expected)
    assert actual.status.tolist() == ["STABLE","STABLE","RISING","STABLE","DECLINING"]
    pd.testing.assert_frame_equal(actual.drop(columns="status"),issued.drop(columns="status"))
    for bad in (history.assign(loyal=1100), history.iloc[1:], pd.concat([history,history])):
        with pytest.raises(ValueError):
            active.confirm_direction(2027,issued,bad)


def test_extension_source_and_retention_have_no_duplicate_keys():
    from ML import forecast_v30 as active, forecast_extension as extension
    extra = pd.read_csv(extension.SOURCE)
    counts = pd.read_csv(active.COUNTS)
    assert len(extra) == 271 and not extra.duplicated(model.KEYS).any()
    assert len(counts) == 696 and not counts.duplicated(model.KEYS).any()
    assert set(extra[extra.category!="IDE"].source_year) == {2026}
    current = extension.eligible(extra.loc[extra.source_year.eq(2026)])
    assert set(map(tuple,current[model.PAIR].values)) == {
        (r["category"],r["skill"]) for r in forecast.current()[:285] if r["category"] in forecast.EXTENSION}
