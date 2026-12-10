"""Time isolation and inference consistency for direct status classification."""
from copy import deepcopy

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("catboost")
pytest.importorskip("sklearn")

from ML import classification
from ML.status_features import build_dataset, extra_features, feature_names
from ML.survey import LABELS


def annual():
    years = {}
    for year in range(2020, 2027):
        k = year - 2020
        shares = {"Python": .1 * 1.2 ** k, "R": .5 * .8 ** k, "SQL": .2 * (1 + .01 * k)}
        years[year] = {("Languages", skill): {
            "category": "Languages", "skill": skill, "adoption": share,
            "wanted": share * .9, "loyalty": .7, "new_interest": .05,
            "mentions": round(1000 * share), "answered": 1000, "loyalty_n": 50,
        } for skill, share in shares.items()}
    return years


def test_future_wave_cannot_change_earlier_features():
    years = annual()
    first = extra_features(years)
    changed = deepcopy(years)
    changed[2026]["Languages", "Python"]["adoption"] = .9
    changed[2026]["Languages", "Python"]["wanted"] = .99
    del changed[2026]["Languages", "R"]
    second = extra_features(changed)
    pd.testing.assert_frame_equal(first.query("source_year < 2026").reset_index(drop=True),
                                  second.query("source_year < 2026").reset_index(drop=True))


def test_source_ranks_include_technology_missing_in_next_year():
    years = annual()
    del years[2021]["Languages", "R"]
    frame = extra_features(years)
    python = frame.query("source_year == 2020 and skill == 'Python'").iloc[0]
    assert python.adoption_rank == pytest.approx(1 / 3)
    samples, _, coverage = build_dataset(years)
    assert "R" not in set(samples.query("target_year == 2021").skill)
    assert coverage[0]["missing_in_next_survey"] == 1


def test_history_uses_only_known_adjacent_years():
    years = annual()
    first = extra_features(years).query("source_year == 2024 and skill == 'Python'").iloc[0]
    assert first.growth_lag2 == pytest.approx(np.log(1.2))
    assert first.log_growth_2y == pytest.approx(2 * np.log(1.2))
    assert first.history_count == 3
    years[2023]["Languages", "Python"]["mentions"] = 1
    second = extra_features(years).query("source_year == 2024 and skill == 'Python'").iloc[0]
    assert np.isnan(second.growth_lag2)
    assert np.isnan(second.growth_acceleration)
    assert second.history_count == 1


def test_class_score_order_does_not_depend_on_library_order():
    class FakeModel:
        classes_ = np.array(["RISING", "DECLINING", "STABLE"])
        def predict_proba(self, rows):
            return np.repeat([[.7, .1, .2]], len(rows), axis=0)
    rows, _, _ = build_dataset(annual())
    config = classification.StatusCandidate("fake")
    scores = classification.predict_scores(config, FakeModel(), rows)
    np.testing.assert_allclose(scores[0], [.1, .2, .7])
    assert set(classification.predict(config, FakeModel(), rows)) == {"RISING"}


@pytest.mark.parametrize("kind", ["baseline", "logistic", "catboost", "extra_trees", "svm"])
def test_classifier_survives_serialization_and_unknown_categories(kind, tmp_path):
    rows, forecast, _ = build_dataset(annual())
    rows = rows.query("target_year < 2026")
    config = classification.StatusCandidate("test", kind=kind)
    model, _ = classification.fit(config, rows)
    forecast["category"] = "Unseen category"
    name = classification.save_verified(config, model, forecast, tmp_path, "model")
    scores = classification.predict_scores(config, model, forecast)
    assert scores.shape == (3, 3)
    np.testing.assert_allclose(scores.sum(axis=1), 1)
    assert (tmp_path / name).stat().st_size > 0


def test_selection_receives_no_test_year(monkeypatch):
    rows, _, _ = build_dataset(annual())
    calls = []
    def fit(config, training):
        calls.append(set(training.target_year))
        return None, None
    monkeypatch.setattr(classification, "fit", fit)
    selected, reports = classification.select(rows.query("target_year < 2026"),
        [classification.StatusCandidate("stable", kind="baseline")])
    assert selected.kind == "baseline"
    assert all(2026 not in years for years in calls)
    for fold in reports[0]["folds"]:
        assert max(fold["training_target_years"]) < fold["validation_target_year"] < 2026


def test_complete_classifier_run_does_not_overwrite_regression(tmp_path, monkeypatch):
    rows, forecast, coverage = build_dataset(annual())
    monkeypatch.setattr(classification, "ROOT", tmp_path)
    monkeypatch.setattr(classification, "candidates", lambda: [classification.StatusCandidate("stable", kind="baseline")])
    bundle, report = classification.train(rows, forecast, [], coverage, tmp_path / "runs")
    assert report["status_classifier"]["n"] == 3
    assert report["status_classifier"]["declining_recall"] == 0
    assert report["legacy_common_cohort"] is None
    assert len(report["artifacts"]) == 5
    saved = pd.read_csv(bundle / "status_forecast_2027.csv")
    assert "predicted_growth" not in saved.columns
    assert set(saved.classified_status) <= set(LABELS)
    assert not (tmp_path / "data").exists()
    prepared, _, _, _ = classification.load_prepared(bundle)
    assert len(prepared) == len(rows)
    (bundle / "samples.csv").write_text("corrupt", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        classification.load_prepared(bundle)


def test_classifier_metrics_include_all_three_classes():
    report = classification.evaluate(LABELS, ["STABLE"] * 3)
    assert report["accuracy"] == pytest.approx(1 / 3)
    assert report["declining_recall"] == 0
    assert report["confusion_labels"] == LABELS
    with pytest.raises(ValueError):
        classification.evaluate(["UNKNOWN"], ["STABLE"])
