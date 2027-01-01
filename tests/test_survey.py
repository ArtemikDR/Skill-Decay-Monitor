import csv

import numpy as np
import pytest

from ML.survey import create_samples, make_features, parse_skills, read_year, status


def annual_record(adoption=.2, mentions=40):
    return dict(category="Languages", skill="Python", adoption=adoption, wanted=.3,
                loyalty=.7, new_interest=.15, mentions=mentions, answered=200, loyalty_n=30)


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


@pytest.mark.parametrize("growth,expected", [(-.1,"STABLE"),(.1,"STABLE"),(-.11,"DECLINING"),(.11,"RISING")])
def test_status_boundaries(growth, expected):
    assert status(growth) == expected
