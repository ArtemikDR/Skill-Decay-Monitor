"""Expand Vekha's catalogue with IDEs from comparable Stack Overflow waves.

This never retrains the VERSION-1.0 model and never recalculates its 113 rows.
All training and held-out testing are by target survey year. This is a distinct
experimental bundle, with an explicit publish gate; a missing answer is not zero.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import pipeline
from .survey import CATEGORIES, MIN_MENTIONS, create_samples, make_forecast_rows, read_year

ROOT = Path(__file__).resolve().parent
CATEGORY = "IDE"
SCHEMA = {
    2021: "NEWCollabTools", 2022: "NEWCollabTools", 2023: "NEWCollabTools",
    2024: "NEWCollabTools", 2025: "DevEnvs", 2026: "DevIDE",
}
ALIASES = {"IntelliJ": "IntelliJ IDEA", "Netbeans": "NetBeans", "PHPStorm": "PhpStorm",
           "Webstorm": "WebStorm", "Goland": "GoLand", "RStudio": "R Studio"}
SOURCES = {year: f"https://media.githubusercontent.com/media/StackExchange/Survey/main/packages/archive/{year}/"
                 + ("survey_results_public.csv" if year == 2026 else "results.csv") for year in SCHEMA}
INDEX_COLUMNS = ["category", "skill", "predicted_status", "adoption_share_pct",
                 "adoption_index", "loyalty_index", "momentum_growth_pct", "momentum_index", "decay_index"]


def load(raw):
    waves, records = {}, []
    for year, prefix in SCHEMA.items():
        mapping = {CATEGORY: ([prefix + "HaveWorkedWith"], [prefix + "WantToWorkWith"])}
        wave, metadata = read_year(raw, year, categories=mapping, aliases=ALIASES)
        if tuple(metadata["columns"].get(CATEGORY, ())) != (prefix + "HaveWorkedWith", prefix + "WantToWorkWith"):
            raise ValueError(f"{year}: требуется пара вопросов о регулярно используемых и желаемых IDE")
        metadata["source"] = SOURCES[year]
        # Do not publish a machine-specific absolute path with the reproducibility record.
        metadata["file"] = Path(metadata["file"]).name
        waves[year] = wave
        records.append(metadata)
    return waves, records


def enough(row):
    return row["mentions"] >= MIN_MENTIONS and row["loyalty_n"] >= MIN_MENTIONS and all(
        np.isfinite(row[name]) for name in ("adoption", "wanted", "loyalty", "new_interest"))


def make_data(waves):
    rows, coverage = create_samples(waves)
    # The denominator of Loyalty consists of users who answered both questions.
    # Require the same support for training/test and for the final 2026 wave.
    keep = [enough(waves[int(r.source_year)][(r.category, r.skill)]) for r in rows.itertuples()]
    rows = rows.loc[keep].copy()
    forecast = make_forecast_rows(waves)
    previous, latest = waves[2025], waves[2026]
    keep = [enough(latest[(r.category, r.skill)]) and (r.category, r.skill) in previous
            and enough(previous[(r.category, r.skill)]) for r in forecast.itertuples()]
    forecast = forecast.loc[keep].copy()
    return rows, forecast, coverage


def index_rows(predictions):
    if predictions.empty:
        return pd.DataFrame(columns=INDEX_COLUMNS)
    out = predictions.copy()
    if not out.category.eq(CATEGORY).all() or out.skill.duplicated().any():
        raise ValueError("Повторяющиеся/чужие технологии")
    out["adoption_share_pct"] = (100 * out.adoption).round(2)
    out["adoption_index"] = (100 * out.adoption.rank(pct=True, method="average")).round(2)
    out["loyalty_index"] = (100 * out.loyalty).round(2)
    out["momentum_growth_pct"] = (100 * out.predicted_growth).round(2)
    out["momentum_index"] = (100 * (0.5 + out.predicted_growth / 0.4).clip(0, 1)).round(2)
    out["decay_index"] = (0.15 * (100 - out.adoption_index) + 0.55 * (100 - out.momentum_index)
                          + 0.30 * (100 - out.loyalty_index)).round(2)
    if not out[["adoption_index", "loyalty_index", "momentum_index", "decay_index"]].notna().all().all():
        raise ValueError("Индекс нельзя публиковать при отсутствии компонент")
    return out[INDEX_COLUMNS].sort_values("skill").reset_index(drop=True)


def eligible_to_publish(metrics, baseline, selected):
    # Momentum uses numeric relative growth; status accuracy/F1 is diagnostic.
    return (selected.kind != "no_change" and metrics["momentum_mae_pp"] < baseline["momentum_mae_pp"] - 1e-12
            and metrics["adoption_mae_pp"] <= baseline["adoption_mae_pp"] + 1e-12)


def core_auxiliary_rows(raw):
    categories = {key: value for key, value in CATEGORIES.items() if key != "Platforms"}
    waves = {year: read_year(raw, year, categories=categories)[0] for year in range(2020, 2027)}
    rows, _ = create_samples(waves)
    keep = [enough(waves[int(r.source_year)][(r.category, r.skill)]) for r in rows.itertuples()]
    return rows.loc[keep].copy()


def numeric_selection(training, auxiliary, options):
    """Only historical IDE targets decide; older core rows are optional training support."""
    from dataclasses import asdict
    reports = []
    for pooled in (False, True):
        for config in options:
            if pooled and config.kind == "no_change":
                continue
            by_scale = {scale: [] for scale in ((1.0,) if config.kind == "no_change" else (.25, .5, 1.0))}
            for past, following in pipeline.rolling_folds(training):
                year = int(following.target_year.iloc[0])
                if pooled:
                    past = pd.concat([past, auxiliary[auxiliary.target_year < year]], ignore_index=True)
                model, iterations = pipeline.fit_model(config, past)
                raw_prediction = pipeline.predict(config, model, following)
                for scale, folds in by_scale.items():
                    metrics = pipeline.evaluate(following.actual_growth, raw_prediction * scale, following.adoption)
                    folds.append({"validation_year": year, "iterations": iterations, **metrics})
            for scale, folds in by_scale.items():
                reports.append({"config": asdict(config), "pooled": pooled, "shrink": scale, "folds": folds,
                                "mean_momentum_mae_pp": float(np.mean([x["momentum_mae_pp"] for x in folds])),
                                "mean_adoption_mae_pp": float(np.mean([x["adoption_mae_pp"] for x in folds])),
                                "mean_macro_f1": float(np.mean([x["macro_f1"] for x in folds]))})
    baseline = next(x for x in reports if x["config"]["kind"] == "no_change")
    valid = [x for x in reports if x["mean_adoption_mae_pp"] <= baseline["mean_adoption_mae_pp"] + 1e-12]
    chosen = min(valid, key=lambda x: (x["mean_momentum_mae_pp"], x["mean_adoption_mae_pp"]))
    return pipeline.Candidate(**chosen["config"]), chosen["pooled"], chosen["shrink"], reports


def observed_rows(waves, forecast):
    latest = waves[2026]
    return pd.DataFrame([{**{name: latest[(CATEGORY, skill)][name] for name in ("category", "skill", "mentions", "answered", "loyalty_n")},
                          "adoption_share_pct": round(latest[(CATEGORY, skill)]["adoption"]*100, 2),
                          "loyalty_pct": round(latest[(CATEGORY, skill)]["loyalty"]*100, 2),
                          "survey_year": 2026, "source": "Stack Overflow Developer Survey"}
                         for skill in sorted(forecast.skill)])


def merge_preserving_baseline(old, new):
    old = old.loc[old.category != CATEGORY].copy()
    if len(old) != 113 or old.skill.str.casefold().duplicated().any():
        raise ValueError("Исходный каталог должен содержать 113 уникальных технологий")
    if set(old.skill.str.casefold()) & set(new.skill.str.casefold()):
        raise ValueError("Новые IDE пересекаются со старой таблицей")
    if list(old.columns) != INDEX_COLUMNS or list(new.columns) != INDEX_COLUMNS:
        raise ValueError("Формат таблиц индекса изменился")
    return pd.concat([old, new], ignore_index=True)


def run(raw, out, *, site_table=None):
    waves, records = load(raw)
    rows, forecast, coverage = make_data(waves)
    training, test = rows[rows.target_year < 2026], rows[rows.target_year == 2026].copy()
    # Match the forecast policy on holdout: require evidence of the preceding
    # wave as well as the training/source wave. No future-derived features.
    test = test[test.previous_growth_available.eq(1)].copy()
    if test.empty or forecast.empty:
        raise ValueError("Недостаточно сопоставимых IDE на 2026/2027")
    options = [pipeline.Candidate("no_change", kind="no_change"),
               pipeline.Candidate("ridge_01", kind="ridge", alpha=0.1),
               pipeline.Candidate("ridge_1", kind="ridge", alpha=1),
               pipeline.Candidate("ridge_10", kind="ridge", alpha=10),
               pipeline.Candidate("ridge_100", kind="ridge", alpha=100),
               pipeline.Candidate("catboost_d2", depth=2),
               pipeline.Candidate("catboost_d3", depth=3),
               pipeline.Candidate("catboost_d3_half2", depth=3, half_life=2.0),
               pipeline.Candidate("catboost_mae_d2", depth=2, loss="MAE")]
    auxiliary = core_auxiliary_rows(raw)
    selected, pooled, shrink, validation = numeric_selection(training, auxiliary, options)
    train_model_rows = pd.concat([training, auxiliary[auxiliary.target_year < 2026]], ignore_index=True) if pooled else training
    tested, _ = pipeline.fit_model(selected, train_model_rows)
    test = pipeline.add_predictions(test, pipeline.predict(selected, tested, test) * shrink)
    metrics = pipeline.evaluate(test.actual_growth, test.predicted_growth, test.adoption)
    baseline = pipeline.evaluate(test.actual_growth, np.zeros(len(test)), test.adoption)
    previous = pipeline.evaluate(test.actual_growth, pipeline.feasible_growth(
        np.expm1(test.previous_log_growth), test.adoption), test.adoption)
    gate = eligible_to_publish(metrics, baseline, selected)
    all_model_rows = pd.concat([rows, auxiliary], ignore_index=True) if pooled else rows
    final_model, iterations = pipeline.fit_model(selected, all_model_rows)
    predictions = pipeline.add_predictions(forecast, pipeline.predict(selected, final_model, forecast) * shrink)
    indices = index_rows(predictions)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    artifact = pipeline.save_verified_model(selected, final_model, predictions, out, "ide_model_2027")
    test.to_csv(out / "ide_holdout_2026.csv", index=False, encoding="utf-8-sig")
    predictions.to_csv(out / "ide_forecast_2027.csv", index=False, encoding="utf-8-sig")
    indices.to_csv(out / "ide_indices_2027.csv", index=False, encoding="utf-8-sig")
    observed_rows(waves, forecast).to_csv(out / "ide_observed_2026.csv", index=False, encoding="utf-8-sig")
    excluded = {skill: "нет сопоставимого предыдущего года или мало ответов" for (cat, skill) in waves[2026]
                if skill not in set(indices.skill)}
    from dataclasses import asdict
    report = {"source": "Stack Overflow Developer Survey (2021–2026)",
              "data_license": "ODbL 1.0", "cell_license": "DbCL 1.0",
              "notice": "Source: Stack Exchange Inc. https://survey.stackoverflow.co/; adapted aggregates, no respondent-level data.",
              "category": CATEGORY, "forecast_year": 2027, "holdout_year": 2026,
              "method": "Same answered-category denominator as version 1.0; 2025 routing and options changed. 2020 collaboration-tool question excluded."
                        " Source years 2021–2026, no global developer-population claims. 2026 holdout target data not used in candidate selection.",
              "sources": records, "coverage": coverage, "training_samples": len(training),
              "training_targets": {int(k): int(v) for k, v in training.target_year.value_counts().items()},
              "selected": asdict(selected), "pooled_training": pooled, "shrink": shrink, "model_training_samples": len(train_model_rows), "holdout": metrics, "baseline_persistence": baseline,
              "evaluation_note": "Second diagnostic evaluation on 2026 after an initial IDE-only experiment; all candidate selection based on earlier IDE targets, not 2026. A future wave is needed for fully independent final confirmation.",
              "baseline_previous_growth": previous, "validation": validation,
              "published": bool(gate and site_table is not None), "passes_quality_gate": bool(gate),
              "candidate_count": len(indices), "excluded_latest": excluded, "model_artifact": artifact,
              "final_iterations": iterations}
    if site_table is not None and gate:
        old = pd.read_csv(site_table, encoding="utf-8-sig")
        merged = merge_preserving_baseline(old, indices)
        merged.to_csv(site_table, index=False, encoding="utf-8-sig")
        report["total_published"] = len(merged)
    (out / "ide_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("selected", "pooled_training", "shrink", "training_samples", "holdout", "baseline_persistence", "passes_quality_gate", "candidate_count", "published")}, indent=2, ensure_ascii=False))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", default=ROOT / "raw", type=Path)
    parser.add_argument("--output", default=ROOT / "runs/ide_extension", type=Path)
    parser.add_argument("--publish", type=Path, help="append new rows to a 113-row site CSV only if the held-out quality gate passes")
    args = parser.parse_args()
    run(args.raw, args.output, site_table=args.publish)


if __name__ == "__main__":
    main()
