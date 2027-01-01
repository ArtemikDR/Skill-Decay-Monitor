# =============================================================================
# Модуль: scripts/validation_status.py
# Назначение: Проверка прогнозов статуса по последовательным годам без подбора по тесту.
# Входные данные: Опросы ML/raw, контрольные таблицы ML/data и, по желанию, архив v12.
# Выходные данные: Отчёт JSON в stdout, без изменения моделей и таблиц сайта.
# Зависимости: requirements-ml.txt, ML.survey, ML.status_features, ML.classification.
# Версия: 0.9
# =============================================================================
"""Run from the repository root with python -m scripts.validation_status."""
import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ML.classification import StatusCandidate, evaluate, fit, predict_scores
from ML.status_features import build_dataset
from ML.survey import LABELS, MIN_MENTIONS, read_year, status

ROOT = Path(__file__).resolve().parents[1] / "ML"
KEYS = ["category", "skill"]
OPTIONS = (
    StatusCandidate("logistic", features="intent", regularization=.1, balanced=True),
    StatusCandidate("trees", kind="extra_trees", depth=6, balanced=True),
)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def predict_year(waves: dict, target: int) -> pd.DataFrame:
    """Issue a status for every eligible source technology before matching outcomes."""
    past = {year: data for year, data in waves.items() if year < target}
    if target - 1 not in past:
        raise ValueError(f"Missing source survey for {target}")
    train, inputs, _ = build_dataset(past)
    if train.target_year.max() >= target or not inputs.source_year.eq(target - 1).all():
        raise ValueError("Invalid forecast horizon")
    issued = inputs[KEYS + ["adoption"]].copy()
    issued["stable"] = "STABLE"
    scores = []
    for option in OPTIONS:
        model, _ = fit(option, train)
        score = predict_scores(option, model, inputs)
        scores.append(score)
        issued[option.name] = np.asarray(LABELS)[score.argmax(axis=1)]
    # Equal weight was fixed in advance. The resulting scores are not calibrated.
    issued["blend"] = np.asarray(LABELS)[np.mean(scores, axis=0).argmax(axis=1)]
    return issued


def verify_keys(frame: pd.DataFrame) -> None:
    if frame[KEYS].isna().any().any() or frame.duplicated(KEYS).any():
        raise ValueError("Missing or repeated technology keys")


def attach_archive(issued: pd.DataFrame, archive: pd.DataFrame, year: int) -> pd.DataFrame:
    """Require the full source population, not just correct or surviving rows."""
    verify_keys(archive)
    if not (archive.target_year.eq(year) & archive.source_year.eq(year - 1)).all():
        raise ValueError("Wrong archive year")
    if not archive.forecast.isin(LABELS).all():
        raise ValueError("Unknown archived status")
    joined = issued.merge(archive[KEYS + ["adoption", "forecast"]], how="outer", on=KEYS,
                          validate="one_to_one", indicator=True, suffixes=("", "_archive"))
    if not joined._merge.eq("both").all() or not np.allclose(
            joined.adoption, joined.adoption_archive, rtol=1e-8, atol=1e-10):
        raise ValueError("Archive source population differs from raw data")
    return joined.drop(columns=["_merge", "adoption_archive"]).rename(columns={"forecast": "archive_v12"})


def observe(issued: pd.DataFrame, future: dict) -> tuple[pd.DataFrame, dict]:
    verify_keys(issued)
    columns = list(issued.columns) + ["actual_growth", "actual_status"]
    rows, unavailable = [], []
    for record in issued.to_dict("records"):
        key = (record["category"], record["skill"])
        outcome = future.get(key)
        if outcome is None or outcome["mentions"] < MIN_MENTIONS:
            reason = "missing" if outcome is None else "low_count"
            unavailable.append([*key, reason])
            continue
        growth = outcome["adoption"] / record["adoption"] - 1
        rows.append({**record, "actual_growth": growth, "actual_status": status(growth)})
    return pd.DataFrame(rows, columns=columns), {
        "issued": len(issued), "matched": len(rows), "unavailable": unavailable,
    }


def compare_saved(scored: pd.DataFrame, saved: pd.DataFrame, year: int) -> pd.DataFrame:
    if not (saved.target_year.eq(year) & saved.source_year.eq(year - 1)).all():
        raise ValueError("Wrong saved test year")
    verify_keys(saved)
    joined = saved.merge(scored, on=KEYS, how="left", suffixes=("_saved", ""), validate="one_to_one")
    for field in ("adoption", "actual_growth"):
        if not np.allclose(joined[field], joined[field + "_saved"], rtol=1e-8, atol=1e-10):
            raise ValueError(f"Saved {field} differs from raw survey")
    if not joined.actual_status.eq(joined.actual_status_saved).all():
        raise ValueError("Saved status differs from raw survey")
    if not joined.predicted_status.eq(joined.predicted_growth.map(status)).all():
        raise ValueError("Saved status differs from saved prediction")
    return joined


def summarize(frame: pd.DataFrame, methods: list[str]) -> dict[str, Any]:
    return {method: evaluate(frame.actual_status, frame[method]) for method in methods}


def run(raw: Path, archive: Path | None) -> dict[str, Any]:
    waves, report = {}, {"sources": {}, "years": {}, "sha256": {}}
    for year in range(2020, 2027):
        waves[year], source = read_year(raw, year)
        report["sources"][year] = {k: source[k] for k in ("sha256", "rows", "answered")}
    saved_path = ROOT / "data" / "weighted_test_2026.csv"
    site_path = ROOT / "data" / "sdm_indices_2027.csv"
    report["sha256"] = {p.name: digest(p) for p in (saved_path, site_path)}
    methods = ["stable", "logistic", "trees", "blend"]
    if archive:
        methods.append("archive_v12")
    for year in range(2024, 2027):
        issued = predict_year(waves, year)
        if archive:
            path = archive / f"cut_{year}_11" / "forecast.csv"
            issued = attach_archive(issued, pd.read_csv(path), year)
            report["sha256"][str(path.relative_to(archive))] = digest(path)
        scored, coverage = observe(issued, waves[year])
        report["years"][year] = {**coverage, "methods": summarize(scored, methods)}
        if year == 2026:
            joined = compare_saved(scored, pd.read_csv(saved_path), year)
            report["saved_cohort"] = summarize(joined, ["predicted_status", *methods])
    report["mean_macro_f1"] = {
        m: float(np.mean([r["methods"][m]["macro_f1"] for r in report["years"].values()]))
        for m in methods
    }
    site = pd.read_csv(site_path)
    verify_keys(site)
    if not site.predicted_status.isin(LABELS).all():
        raise ValueError("Unknown site status")
    report["site_2027"] = {
        "issued": len(site), "classes": site.predicted_status.value_counts().reindex(LABELS, fill_value=0).to_dict(),
        "categories": site.category.value_counts().to_dict(),
        "eligible_in_survey": sum(int(v["mentions"] >= MIN_MENTIONS) for v in waves[2026].values()),
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=ROOT / "raw")
    parser.add_argument("--archive", type=Path, help="Optional directory containing cut_YYYY_11/forecast.csv")
    args = parser.parse_args()
    print(json.dumps(run(args.raw, args.archive), ensure_ascii=True, indent=2, allow_nan=False))

