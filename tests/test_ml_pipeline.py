"""Temporal isolation, survey schema changes, and saved forecast consistency."""
import csv
import json

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("catboost", reason="Install requirements-ml.txt to run training checks")
pytest.importorskip("sklearn")

from ML import pipeline
from ML.loyalty_index import main as indices
from ML.survey import create_samples, make_features, parse_skills, read_year, status


def annual_record(adoption=.2, mentions=40):
    return dict(category="Languages", skill="Python", adoption=adoption, wanted=.3,
                loyalty=.7, new_interest=.15, mentions=mentions, answered=200, loyalty_n=30)


def samples():
    years = {year: {("Languages", "Python"): annual_record(.2 + .01 * (year - 2020))}
             for year in range(2020, 2027)}
    frame, _ = create_samples(years)
    return frame


def test_new_cloud_columns_and_missing_answers(tmp_path):
    path = tmp_path / "2026.txt"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["CloudPlatHaveWorkedWith", "CloudPlatWantToWorkWith"])
        writer.writerows([["AWS", "AWS"], ["None of these", "AWS"], ["NA", "AWS"]])
    annual, metadata = read_year(tmp_path, 2026)
    aws = annual["Platforms", "Amazon Web Services (AWS)"]
    assert aws["answered"] == 2
    assert aws["adoption"] == .5
    assert metadata["columns"]["Platforms"][0] == "CloudPlatHaveWorkedWith"
    assert len(metadata["sha256"]) == 64
    assert parse_skills("NA") is None
    assert parse_skills("None of these") == set()


def test_new_interest_uses_nonusers_with_both_answers(tmp_path):
    with (tmp_path / "2025.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["LanguageHaveWorkedWith", "LanguageWantToWorkWith"])
        writer.writerows([["Python", "Python"]] * 20 + [["R", "Python"]] * 20)
    annual, _ = read_year(tmp_path, 2025)
    python = annual["Languages", "Python"]
    assert python["loyalty"] == 1
    assert python["new_interest"] == 1
    assert python["wanted"] == 1


def test_absent_technology_is_not_a_zero_target():
    key = ("Languages", "Python")
    years = {2024: {key: annual_record(), ("Languages", "R"): annual_record()},
             2025: {key: annual_record(.22)}}
    pairs, coverage = create_samples(years)
    assert list(pairs.skill) == ["Python"]
    assert pairs.actual_growth.iloc[0] == pytest.approx(.1)
    assert coverage[0]["missing_in_next_survey"] == 1


def test_small_previous_wave_does_not_produce_a_trend():
    row = make_features(annual_record(), annual_record(.01, mentions=1))
    assert np.isnan(row["previous_log_growth"])
    assert row["previous_growth_available"] == 0


def test_wave_centering_is_local_to_each_training_year():
    rows = samples()
    rows = pd.concat([rows, rows.assign(target_log_growth=rows.target_log_growth + .2)], ignore_index=True)
    config = pipeline.Candidate("centered", center_wave=True)
    centered = pipeline.training_target(config, rows)
    assert centered.groupby([rows.target_year, rows.category]).median().eq(0).all()
    earlier = rows[rows.target_year < 2025]
    pd.testing.assert_series_equal(pipeline.training_target(config, earlier), centered.loc[earlier.index])


def test_whole_years_stay_together():
    for train, validation in pipeline.rolling_folds(samples()):
        assert train.target_year.max() < validation.target_year.min()
        assert validation.target_year.nunique() == 1
    with pytest.raises(ValueError, match="3 обучающих"):
        list(pipeline.rolling_folds(samples().query("target_year < 2023")))


def test_selection_never_receives_the_test_wave(monkeypatch):
    calls = []
    def fit(config, training):
        calls.append(set(training.target_year))
        return None, None
    monkeypatch.setattr(pipeline, "fit_model", fit)
    train = samples().query("target_year < 2026")
    selected, reports = pipeline.select_model(train, [pipeline.Candidate("zero", kind="no_change")])
    assert selected.kind == "no_change"
    assert all(2026 not in years for years in calls)
    for fold in reports[0]["folds"]:
        assert max(fold["train_target_years"]) < fold["validation_target_year"] < 2026


def test_feasible_forecast_and_metrics():
    growth = pipeline.feasible_growth([5, -2], [.8, .2])
    np.testing.assert_allclose(growth, [.25, -1])
    measured = pipeline.evaluate([-.2, 0, .2], [.25, 0, .2], [.2, .3, .4])
    assert measured["accuracy"] == pytest.approx(2 / 3)
    assert measured["declining_recall"] == 0
    with pytest.raises(ValueError):
        pipeline.feasible_growth([np.inf], [.2])


@pytest.mark.parametrize("growth,expected", [(-.1,"STABLE"),(.1,"STABLE"),(-.11,"DECLINING"),(.11,"RISING")])
def test_status_boundaries(growth, expected):
    assert status(growth) == expected


@pytest.mark.parametrize("kind", ["no_change", "ridge", "catboost"])
def test_saved_model_predicts_identically(kind, tmp_path):
    rows = pd.concat([samples(), samples().assign(skill="R", adoption=.4, target_log_growth=-.1)], ignore_index=True)
    config = pipeline.Candidate("test", kind=kind)
    model, _ = pipeline.fit_model(config, rows)
    name = pipeline.save_verified_model(config, model, rows, tmp_path, "model")
    assert (tmp_path / name).stat().st_size > 0


def test_bundle_indices_do_not_write_to_site(tmp_path):
    source = tmp_path / "forecast_2027.csv"
    pipeline.add_predictions(pd.DataFrame([annual_record()]), np.array([-.2])).to_csv(source, index=False)
    result = indices(source=source, output_dir=tmp_path)
    assert result.predicted_status.iloc[0] == "DECLINING"
    assert result.momentum_index.iloc[0] == 0
    assert (tmp_path / "sdm_indices_2027.csv").is_file()


def test_failed_baseline_check_cannot_publish(tmp_path):
    bundle, site = tmp_path / "bundle", tmp_path / "site"
    bundle.mkdir()
    (bundle / "report.json").write_text(json.dumps({"passes_baseline_check": False}), encoding="utf-8")
    with pytest.raises(ValueError, match="baseline"):
        pipeline.publish_bundle(bundle, site)
    assert not site.exists()


def test_complete_run_saves_consistent_bundle_and_detects_tampering(tmp_path, monkeypatch):
    def load(raw, year):
        return {("Languages", "Python"): annual_record(.2 + .01 * (year - 2020))}, {
            "year": year, "rows": 200, "columns": {"Languages": ["have", "want"]}}
    monkeypatch.setattr(pipeline, "read_year", load)
    monkeypatch.setattr(pipeline, "candidates", lambda: [pipeline.Candidate("zero", kind="no_change")])
    monkeypatch.setattr(pipeline, "ROOT", tmp_path)
    bundle, report = pipeline.run(tmp_path / "raw", output=tmp_path / "runs")
    assert not report["passes_baseline_check"]
    assert (bundle / "model.json").stat().st_size > 0
    assert len(report["artifacts"]) == 7
    forecast = pd.read_csv(bundle / "forecast_2027.csv")
    np.testing.assert_allclose(forecast.predicted_adoption, forecast.adoption * (1 + forecast.predicted_growth))
    assert not (tmp_path / "data").exists()
    report["passes_baseline_check"] = True
    (bundle / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (bundle / "forecast_2027.csv").write_text("corrupt", encoding="utf-8")
    with pytest.raises(ValueError, match="целостность"):
        pipeline.publish_bundle(bundle, tmp_path / "data")
