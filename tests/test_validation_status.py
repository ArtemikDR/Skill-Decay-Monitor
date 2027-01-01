# =============================================================================
# Модуль: tests/test_validation_status.py
# Назначение: Контроль временной изоляции и сопоставимости прогнозов технологий.
# Входные данные: Малые годовые таблицы для проверки граничных случаев.
# Выходные данные: Результаты pytest.
# Зависимости: pytest, pandas, scripts.validation_status, requirements-ml.txt.
# Версия: 0.9
# =============================================================================
from copy import deepcopy

import pandas as pd
import pytest

pytest.importorskip("catboost")
pytest.importorskip("sklearn")

from scripts.validation_future import evaluate_future, frozen_site
from scripts.validation_status import attach_archive, compare_saved, observe, predict_year, summarize


def surveys() -> dict:
    waves = {}
    counts = [(80, 60, 35), (70, 60, 45), (50, 60, 55), (40, 60, 65)]
    for year, values in enumerate(counts, 2022):
        waves[year] = {
            ("Languages", skill): dict(category="Languages", skill=skill,
                                        mentions=n, answered=100, adoption=n / 100, loyalty_n=n,
                                        wanted=.52, loyalty=.6, new_interest=.25)
            for skill, n in zip("ABC", values)
        }
    return waves


def test_future_mutation_does_not_change_any_forecast() -> None:
    waves = surveys()
    expected = predict_year(waves, 2025)
    altered = deepcopy(waves)
    altered[2025].pop(("Languages", "C"))
    altered[2025]["Languages", "A"].update(adoption=.99, mentions=99)
    altered[2026] = {}
    pd.testing.assert_frame_equal(predict_year(altered, 2025), expected)
    assert set(expected.skill) == {"A", "B", "C"}
    assert "actual_status" not in expected
    with pytest.raises(ValueError, match="Missing source"):
        predict_year(waves, 2027)


def test_missing_outcomes_appear_in_coverage_and_never_as_declines() -> None:
    issued = pd.DataFrame(dict(category=["Languages"] * 4, skill=list("ABCD"),
                               adoption=[.5, .6, .55, .4], stable=["STABLE"] * 4))
    following = surveys()[2025]
    following['Languages', 'D'] = dict(adoption=.4, mentions=40)
    following.pop(("Languages", "B"))
    following["Languages", "C"].update(mentions=19, adoption=.19)
    scored, coverage = observe(issued, following)
    assert coverage == {"issued": 4, "matched": 2,
                        "unavailable": [["Languages", "B", "missing"], ["Languages", "C", "low_count"]]}
    report = summarize(scored, ["stable"])["stable"]
    assert report["n"] == 2
    assert report["declining_recall"] == 0
    assert report["macro_f1"] == pytest.approx(2 / 9)


def test_stale_archive_and_deleted_forecasts_rejected() -> None:
    issued = pd.DataFrame(dict(category=["Languages"] * 2, skill=list("AB"), adoption=[.5, .6]))
    archive = issued.assign(source_year=2024, target_year=2025, forecast="STABLE")
    assert len(attach_archive(issued, archive, 2025)) == 2
    for bad in (archive.iloc[:1], archive.assign(source_year=2025), archive.assign(forecast="UNKNOWN"),
                archive.assign(adoption=.4), pd.concat([archive, archive])):
        with pytest.raises(ValueError):
            attach_archive(issued, bad, 2025)


def test_saved_cohort_requires_same_target_and_consistent_label() -> None:
    issued = pd.DataFrame(dict(category=["Languages"], skill=["A"], adoption=[.5]))
    scored, _ = observe(issued, surveys()[2025])
    saved = scored.assign(target_year=2025, source_year=2024, predicted_growth=.03, predicted_status="STABLE")
    assert len(compare_saved(scored, saved, 2025)) == 1
    for bad in (saved.assign(actual_status="STABLE"), saved.assign(predicted_status="RISING"),
                saved.assign(actual_growth=-.55), saved.assign(skill="B"), saved.assign(target_year=2024)):
        with pytest.raises(ValueError):
            compare_saved(scored, bad, 2025)


def test_changed_snapshot_refused(tmp_path) -> None:
    path = tmp_path / "edited.csv"
    path.write_text("category,skill,predicted_status\nLanguages,Java,STABLE\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Site forecast changed"):
        frozen_site(path)


def test_future_common_cohort_and_full_population_are_distinct() -> None:
    frame = pd.DataFrame(dict(category=["Languages", "Languages", "Languages", "Platforms"],
                              skill=list("ABCD"), adoption=[.5, .6, .55, .7],
                              site=["STABLE", "STABLE", "RISING", None], stable=["STABLE"] * 4,
                              archive_v12=["DECLINING", "STABLE", "RISING", "STABLE"]))
    outcomes = surveys()[2025]
    with pytest.raises(ValueError, match="Missing 2027 categories"):
        evaluate_future(frame, outcomes)
    outcomes["Platforms", "D"] = dict(mentions=40, adoption=.4)
    results = evaluate_future(frame, outcomes)
    assert results["common"]["matched"] == 3
    assert results["common"]["methods"]["archive_v12"]["macro_f1"] == 1
    assert results["all"]["matched"] == 4
    assert "site" not in results["all"]["methods"]
    assert results["all"]["methods"]["archive_v12"]["declining_recall"] == .5

def test_v27_uses_same_cohort_for_f1_and_growth_mae():
    frame = pd.DataFrame(dict(category=["Languages", "Languages", "Languages", "Platforms"],
                              skill=list("ABCD"), adoption=[.5, .6, .55, .7],
                              site=["STABLE", "STABLE", "RISING", None], stable=["STABLE"] * 4,
                              archive_v12=["DECLINING", "STABLE", "RISING", "STABLE"],
                              v27=["DECLINING", "STABLE", "RISING", None], growth_v27=[-.2, .0, .2, None]))
    outcomes = surveys()[2025]
    outcomes["Platforms", "D"] = dict(mentions=40, adoption=.4)
    frame["v28"] = frame.v27
    frame["growth_v28"] = frame.growth_v27
    frame["v29"] = frame.v28
    frame["growth_v29"] = frame.growth_v28
    frame["v30"] = frame.v29
    frame["growth_v30"] = frame.growth_v29
    results = evaluate_future(frame, outcomes)
    assert results["v30"]["mae_pp"] == results["v29"]["mae_pp"] == results["v28"]["mae_pp"] == results["v27"]["mae_pp"]
    assert results["v27"]["matched"] == 3 and results["all"]["matched"] == 4
    expected = [abs(outcomes["Languages",r.skill]["adoption"]/r.adoption - 1 - r.growth_v27)
                for r in frame.iloc[:3].itertuples()]
    assert results["v27"]["mae_pp"] == pytest.approx(sum(expected)*100/3)
    assert results["common"]["methods"]["v27"]["macro_f1"] == 1

def test_catalog_marks_missing_questions_without_creating_observations():
    from scripts.validation_future import evaluate_catalog
    frame = pd.DataFrame(dict(category=["Languages"]*3+["IDE"]*3, skill=list("ABCDEF"), adoption=[.4]*6,
                              v30=["STABLE","RISING","DECLINING"]*2, stable=["STABLE"]*6,
                              growth_v30=[0,.25,-.25]*2))
    truth = {("Languages",s): {"mentions":100,"adoption":a} for s,a in zip("ABC", [.4,.5,.3])}
    result = evaluate_catalog(frame, truth)
    assert result["combined"]["matched"] == 3
    assert result["extra"]["matched"] == 0 and "mae_pp" not in result["extra"]
    truth.update({("IDE",s): {"mentions":70,"adoption":a} for s,a in zip("DEF", [.4,.5,.3])})
    updated = evaluate_catalog(frame, truth)
    assert updated["combined"]["matched"] == 6 and updated["extra"]["mae_pp"] == pytest.approx(0)
