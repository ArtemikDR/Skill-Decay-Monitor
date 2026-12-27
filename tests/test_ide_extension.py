import csv
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("catboost", reason="Install requirements-ml.txt")
pytest.importorskip("sklearn")

from ML import ide_extension as m
from ML.survey import read_year, parse_skills
from ML.pipeline import Candidate


def test_exact_ide_schema_with_aliases_and_missing_answers(tmp_path):
    with (tmp_path / "2026.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["DevIDEHaveWorkedWith", "DevIDEWantToWorkWith"])
        writer.writerows([["IntelliJ", "IntelliJ IDEA"]] * 20
                         + [["Netbeans", "IntelliJ IDEA"]] * 20 + [["NA", "IntelliJ IDEA"]])
    wave, metadata = read_year(tmp_path, 2026,
                              categories={"IDE": (["DevIDEHaveWorkedWith"], ["DevIDEWantToWorkWith"])},
                              aliases=m.ALIASES)
    record = wave["IDE", "IntelliJ IDEA"]
    assert record["answered"] == 40
    assert record["loyalty_n"] == 20
    assert record["adoption"] == .5 and record["loyalty"] == 1
    assert set(wave) == {("IDE", "NetBeans"), ("IDE", "IntelliJ IDEA")}
    assert parse_skills("IntelliJ") == {"IntelliJ"}  # original parser defaults unchanged
    assert len(metadata["sha256"]) == 64


def test_index_formula_and_no_conflation_with_old_category():
    rows = pd.DataFrame([dict(category="IDE", skill="A", adoption=.3, loyalty=.5, predicted_growth=.1, predicted_status="STABLE"),
                         dict(category="IDE", skill="B", adoption=.7, loyalty=.8, predicted_growth=-.2, predicted_status="DECLINING")])
    result = m.index_rows(rows)
    assert list(result.adoption_index) == [50., 100.]
    assert list(result.momentum_index) == [75., 0.]
    np.testing.assert_allclose(result.decay_index, (.15*(100-result.adoption_index)
        +.55*(100-result.momentum_index)+.30*(100-result.loyalty_index)).round(2))
    with pytest.raises(ValueError):
        m.index_rows(rows.assign(loyalty=np.nan))


def test_publish_requires_better_numeric_forecast_not_higher_class_f1():
    baseline = {"momentum_mae_pp": 10., "adoption_mae_pp": 1., "macro_f1": .5}
    numeric_better = {"momentum_mae_pp": 9., "adoption_mae_pp": .9, "macro_f1": .4}
    assert m.eligible_to_publish(numeric_better, baseline, Candidate("ridge", kind="ridge"))
    assert not m.eligible_to_publish(numeric_better, baseline, Candidate("zero", kind="no_change"))
    assert not m.eligible_to_publish({**numeric_better, "momentum_mae_pp": 10.1}, baseline, Candidate("ridge", kind="ridge"))
    assert not m.eligible_to_publish({**numeric_better, "adoption_mae_pp": 1.1}, baseline, Candidate("ridge", kind="ridge"))


def test_merge_preserves_all_113_baseline_rows():
    old = pd.read_csv(m.ROOT / "data/sdm_indices_2027.csv")
    old = old[old.category != m.CATEGORY].reset_index(drop=True)
    new = m.index_rows(pd.DataFrame([dict(category="IDE", skill="Visual Studio Code", adoption=.7, loyalty=.8,
                                         predicted_growth=.01, predicted_status="STABLE")]))
    merged = m.merge_preserving_baseline(old, new)
    pd.testing.assert_frame_equal(old, merged.iloc[:113].reset_index(drop=True))
    assert len(merged) == 114
    with pytest.raises(ValueError):
        m.merge_preserving_baseline(old, new.assign(skill=old.skill.iloc[0]))


def test_historical_selection_ignores_auxiliary_holdout(monkeypatch):
    years = list(range(2022, 2026))
    training = pd.DataFrame(dict(target_year=years, actual_growth=[.03]*4, adoption=[.5]*4))
    aux = pd.DataFrame(dict(target_year=[2021, 2022, 2023, 2024, 2025, 2026],
                            actual_growth=[.02]*6, adoption=[.4]*6))
    seen = []
    def fit(config, rows):
        seen.append(rows.target_year.max())
        return None, None
    monkeypatch.setattr(m.pipeline, "fit_model", fit)
    monkeypatch.setattr(m.pipeline, "predict", lambda config, model, rows: np.zeros(len(rows)))
    chosen, pooled, shrink, reports = m.numeric_selection(training, aux,
        [Candidate("zero", kind="no_change"), Candidate("ridge", kind="ridge")])
    assert max(seen) == 2024
    assert all(f["validation_year"] < 2026 for x in reports for f in x["folds"])
    assert chosen.kind == "no_change" and not pooled and shrink == 1.
