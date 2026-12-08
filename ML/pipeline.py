"""Select models on past years, then evaluate once on the latest transition."""
import argparse
import hashlib
import json
import platform
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .survey import (COUNT_FEATURES, LABELS, SHARE_FEATURES, STATUS_LIMIT, create_samples,
                     make_forecast_rows, read_year, status)

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Candidate:
    name: str
    kind: str = "catboost"
    depth: int = 3
    half_life: float | None = None
    include_counts: bool = False
    alpha: float = 10.0
    loss: str = "Huber:delta=0.35"
    center_wave: bool = False

    @property
    def features(self):
        return SHARE_FEATURES + (COUNT_FEATURES if self.include_counts else [])


def candidates():
    return [Candidate("no_change", kind="no_change"),
            Candidate("ridge_10", kind="ridge", alpha=10),
            Candidate("ridge_100", kind="ridge", alpha=100),
            *[Candidate(f"catboost_d{d}_half{half}", depth=d, half_life=half)
              for d in (3, 5) for half in (None, 2.0)],
            *[Candidate(f"catboost_mae_d{d}_half{half}", depth=d, half_life=half, loss="MAE")
              for d in (3, 5) for half in (None, 2.0)],
            Candidate("ridge_centered", kind="ridge", alpha=100, center_wave=True),
            *[Candidate(f"catboost_centered_half{half}", half_life=half, center_wave=True)
              for half in (None, 2.0)],
            Candidate("catboost_counts_ablation", include_counts=True, half_life=2.0)]


def time_weights(rows, half_life):
    if half_life is None:
        return np.ones(len(rows))
    return 2.0 ** (-(rows.target_year.max() - rows.target_year.to_numpy()) / half_life)


def rolling_folds(rows):
    years = sorted(rows.target_year.unique())
    if len(years) < 3:
        raise ValueError("Для выбора модели нужны минимум 3 обучающих перехода до тестового года")
    # Split whole survey waves: technologies from the same target year stay together.
    for year in years[2:]:
        yield rows[rows.target_year < year].copy(), rows[rows.target_year == year].copy()


def _catboost(config, iterations):
    return CatBoostRegressor(iterations=iterations, depth=config.depth, learning_rate=0.035,
                             l2_leaf_reg=20, loss_function=config.loss, eval_metric="MAE",
                             random_seed=42, verbose=False, allow_writing_files=False, thread_count=4)


def training_target(config, rows):
    target = rows.target_log_growth
    if config.center_wave:
        # Alternative hypothesis: future category-wide median growth is zero.
        # Remove survey-wave shifts using TRAINING targets only; never center
        # validation/test answers or add an unknown future median at prediction.
        target = target - rows.groupby(["target_year", "category"]).target_log_growth.transform("median")
    return target


def fit_model(config, rows):
    if rows.empty:
        raise ValueError("Пустая обучающая выборка")
    if config.kind == "no_change":
        return None, None
    features = config.features
    if config.kind == "ridge":
        numeric = [x for x in features if x != "category"]
        transform = ColumnTransformer([
            ("numeric", make_pipeline(SimpleImputer(strategy="median", add_indicator=True,
                                                    keep_empty_features=True), StandardScaler()), numeric),
            ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["category"]),
        ])
        model = make_pipeline(transform, Ridge(alpha=config.alpha))
        model.fit(rows[features], training_target(config, rows),
                  ridge__sample_weight=time_weights(rows, config.half_life))
        return model, None
    if config.kind != "catboost":
        raise ValueError(f"Неизвестная модель: {config.kind}")
    iterations = 600
    if rows.target_year.nunique() >= 2:
        # The early stopping wave is inside the outer training period.
        stop_year = rows.target_year.max()
        earlier, stopping = rows[rows.target_year < stop_year], rows[rows.target_year == stop_year]
        probe = _catboost(config, iterations)
        probe.fit(earlier[features], training_target(config, earlier), cat_features=["category"],
                  sample_weight=time_weights(earlier, config.half_life),
                  eval_set=(stopping[features], stopping.target_log_growth),
                  early_stopping_rounds=60, use_best_model=True)
        iterations = max(1, probe.tree_count_)
    model = _catboost(config, iterations)
    model.fit(rows[features], training_target(config, rows), cat_features=["category"],
              sample_weight=time_weights(rows, config.half_life))
    return model, iterations


def feasible_growth(growth, adoption):
    adoption = np.asarray(adoption, dtype=float)
    growth = np.asarray(growth, dtype=float)
    if np.any(~np.isfinite(growth)) or np.any(~np.isfinite(adoption)) or np.any((adoption <= 0) | (adoption > 1)):
        raise ValueError("Для прогноза нужны конечные значения и доля в интервале (0, 1]")
    return np.clip(adoption * (1 + growth), 0, 1) / adoption - 1


def predict(config, model, rows):
    log_growth = np.zeros(len(rows)) if config.kind == "no_change" else model.predict(rows[config.features])
    return feasible_growth(np.expm1(np.clip(log_growth, -8, 8)), rows.adoption)


def evaluate(actual, predicted, adoption):
    actual, predicted = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    if not len(actual) or len(actual) != len(predicted) or not np.isfinite(actual).all() or not np.isfinite(predicted).all():
        raise ValueError("Некорректные значения для оценки")
    true, pred = [status(x) for x in actual], [status(x) for x in predicted]
    matrix = np.zeros((3, 3), dtype=int)
    for a, b in zip(true, pred):
        matrix[LABELS.index(a), LABELS.index(b)] += 1
    totals, predicted_totals, diagonal = matrix.sum(axis=1), matrix.sum(axis=0), matrix.diagonal()
    recall = np.divide(diagonal, totals, out=np.zeros(3), where=totals > 0)
    f1 = np.divide(2 * diagonal, totals + predicted_totals, out=np.zeros(3), where=(totals + predicted_totals) > 0)
    return {"n": len(actual), "accuracy": float(diagonal.sum() / len(actual)),
            "balanced_accuracy": float(recall[totals > 0].mean()), "macro_f1": float(f1.mean()),
            "declining_recall": float(recall[0]) if totals[0] else None,
            "momentum_mae_pp": float(np.abs(actual - predicted).mean() * 100),
            "growth_bias_pp": float((predicted - actual).mean() * 100),
            "adoption_mae_pp": float((np.abs((actual - predicted) * np.asarray(adoption))).mean() * 100),
            "actual_counts": dict(zip(LABELS, map(int, totals))),
            "predicted_counts": dict(zip(LABELS, map(int, predicted_totals))),
            "confusion_labels": LABELS, "confusion_matrix": matrix.tolist()}


def select_model(training, options=None):
    options = candidates() if options is None else options
    folds = list(rolling_folds(training))
    reports = []
    for config in options:
        results = []
        for past, following in folds:
            model, iterations = fit_model(config, past)
            metrics = evaluate(following.actual_growth, predict(config, model, following), following.adoption)
            results.append({"train_target_years": sorted(map(int, past.target_year.unique())),
                            "validation_target_year": int(following.target_year.iloc[0]),
                            "iterations": iterations, **metrics})
        report = {"candidate": asdict(config), "folds": results,
                  "mean_macro_f1": float(np.mean([x["macro_f1"] for x in results])),
                  "mean_mae_pp": float(np.mean([x["momentum_mae_pp"] for x in results]))}
        reports.append(report)
        print(f"{config.name}: CV macro-F1={report['mean_macro_f1']:.3f}, MAE={report['mean_mae_pp']:.2f} п.п.", flush=True)
    baseline = next(r for r in reports if r["candidate"]["kind"] == "no_change")
    # A status improvement must not come at the expense of worse numeric forecasts.
    eligible = [r for r in reports if r["mean_mae_pp"] <= baseline["mean_mae_pp"] + 1e-12]
    best = max(eligible, key=lambda r: (r["mean_macro_f1"], -r["mean_mae_pp"]))
    return Candidate(**best["candidate"]), reports


def add_predictions(rows, growth):
    result = rows.copy()
    result["predicted_growth"] = growth
    result["predicted_status"] = [status(x) for x in growth]
    result["predicted_adoption"] = result.adoption * (1 + growth)
    return result


def save_verified_model(config, model, rows, directory, name):
    directory = Path(directory)
    if config.kind == "no_change":
        path = directory / f"{name}.json"
        path.write_text(json.dumps({"kind": "no_change"}), encoding="utf-8")
        restored = None
    elif config.kind == "catboost":
        path = directory / f"{name}.cbm"
        model.save_model(str(path))
        restored = CatBoostRegressor().load_model(str(path))
    else:
        path = directory / f"{name}.joblib"
        joblib.dump(model, path)
        restored = joblib.load(path)
    if not path.stat().st_size:
        raise RuntimeError("Сохранён пустой файл модели")
    np.testing.assert_allclose(predict(config, model, rows), predict(config, restored, rows), rtol=1e-10, atol=1e-12)
    return path.name


def compare_legacy(test, directory):
    path = Path(directory) / "weighted_test_2026.csv"
    if not path.exists():
        return None
    legacy = pd.read_csv(path)
    if set(legacy.target_year) != set(test.target_year):
        return None
    joined = test.merge(legacy[["category", "skill", "actual_growth", "predicted_growth"]],
                        on=["category", "skill"], suffixes=("", "_legacy"), validate="one_to_one")
    same_target = np.isclose(joined.actual_growth, joined.actual_growth_legacy, rtol=1e-8, atol=1e-10)
    comparable = joined[same_target]
    if comparable.empty:
        return {"n": 0, "changed_targets": len(joined)}
    return {"n": len(comparable), "changed_targets": int((~same_target).sum()),
            "previous_model": evaluate(comparable.actual_growth, comparable.predicted_growth_legacy, comparable.adoption),
            "selected_model": evaluate(comparable.actual_growth, comparable.predicted_growth, comparable.adoption)}


def class_coverage(rows):
    grouped = rows.groupby(["target_year", "category", "actual_status"]).size()
    return [{"target_year": int(y), "category": c, "status": s, "n": int(n)}
            for (y, c, s), n in grouped.items()]


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish_bundle(bundle, destination):
    bundle, destination = Path(bundle), Path(destination)
    report = json.loads((bundle / "report.json").read_text(encoding="utf-8"))
    if not report["passes_baseline_check"]:
        raise ValueError("Публикация отклонена: модель не превзошла baseline по macro-F1 при MAE не хуже baseline")
    names = ["forecast_2027.csv", "adoption_index_2026.csv", "sdm_indices_2027.csv"]
    if report["forecast_year"] != 2027:
        raise ValueError("Текущий сайт ожидает прогноз на 2027 год")
    if not all((bundle / name).is_file() for name in names):
        raise ValueError("Неполный набор результатов")
    for name, expected in report["artifacts"].items():
        if Path(name).name != name or not (bundle / name).is_file() or file_hash(bundle / name) != expected:
            raise ValueError(f"Нарушена целостность результата: {name}")
    destination.mkdir(parents=True, exist_ok=True)
    backup = bundle / "previous_site_data"
    backup.mkdir(exist_ok=False)
    existed = {name: (destination / name).exists() for name in names}
    for name in names:
        if existed[name]:
            shutil.copy2(destination / name, backup / name)
    try:
        for name in names:
            staging = destination / f".{name}.tmp"
            shutil.copy2(bundle / name, staging)
            staging.replace(destination / name)
    except Exception:
        for name in names:
            if existed[name]:
                shutil.copy2(backup / name, destination / name)
            else:
                (destination / name).unlink(missing_ok=True)
        raise
    finally:
        for name in names:
            (destination / f".{name}.tmp").unlink(missing_ok=True)


def run(raw, start_year=2020, test_year=2026, output=None, publish=False):
    if test_year - start_year < 4:
        raise ValueError("Нужны минимум 5 волн: обучение, временная валидация и отдельный тест")
    output = ROOT / "runs" if output is None else Path(output)
    years, sources = {}, []
    for year in range(start_year, test_year + 1):
        years[year], source = read_year(raw, year)
        sources.append(source)
        print(f"{year}: {source['rows']:,} анкет, категории {', '.join(source['columns'])}", flush=True)
    samples, coverage = create_samples(years)
    training = samples[samples.target_year < test_year].copy()
    test = samples[samples.target_year == test_year].copy()
    if test.empty:
        raise ValueError("Пустая тестовая выборка")
    selected, selection = select_model(training)
    print(f"Выбрана по прошлым годам: {selected.name}", flush=True)
    evaluated_model, evaluation_iterations = fit_model(selected, training)
    test = add_predictions(test, predict(selected, evaluated_model, test))
    measured = evaluate(test.actual_growth, test.predicted_growth, test.adoption)
    baseline = evaluate(test.actual_growth, np.zeros(len(test)), test.adoption)
    last = feasible_growth(np.expm1(test.previous_log_growth.fillna(0)), test.adoption)
    passes = measured["macro_f1"] > baseline["macro_f1"] and measured["momentum_mae_pp"] <= baseline["momentum_mae_pp"]
    final_model, final_iterations = fit_model(selected, samples)
    forecast = make_forecast_rows(years)
    forecast = add_predictions(forecast, predict(selected, final_model, forecast))
    report = {"schema_version": 1, "selected_candidate": asdict(selected), "features": selected.features,
              "status_threshold": STATUS_LIMIT, "test_year": test_year, "forecast_year": test_year + 1,
              "training_samples": len(training), "testing_samples": len(test), "final_training_samples": len(samples),
              "evaluation_iterations": evaluation_iterations, "final_iterations": final_iterations,
              "selected_model": measured, "baseline_no_change": baseline,
              "baseline_last_growth": evaluate(test.actual_growth, last, test.adoption),
              "passes_baseline_check": bool(passes), "validation": selection,
              "legacy_common_cohort": compare_legacy(test, ROOT / "data"),
              "coverage": coverage, "class_coverage": class_coverage(samples), "sources": sources,
              "versions": {name: version(name) for name in ("numpy", "pandas", "catboost", "scikit-learn", "joblib", "scipy")},
              "python": platform.python_version(),
              "limitations": ["2026 was inspected in earlier experiments; this is a diagnostic holdout.",
                              "Survey responses are self-selected; adoption is not employer demand.",
                              "Missing technologies/questions are excluded, not converted to zero.",
                              "Centered candidates assume zero median category growth in the forecast wave.",
                              "Hyperparameters and feature sets are selected only before the test year."]}
    output.mkdir(parents=True, exist_ok=True)
    run_name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with tempfile.TemporaryDirectory(dir=output, prefix=".training-") as temporary:
        directory = Path(temporary)
        report["evaluation_model_file"] = save_verified_model(selected, evaluated_model, test, directory, "evaluation_model")
        report["forecast_model_file"] = save_verified_model(selected, final_model, forecast, directory, "model")
        samples.to_csv(directory / "samples.csv", index=False)
        test.to_csv(directory / f"test_predictions_{test_year}.csv", index=False)
        source = directory / f"forecast_{test_year + 1}.csv"
        forecast.to_csv(source, index=False)
        # Reuse the same index formulas used by the site.
        from .loyalty_index import main as calculate_indices
        calculate_indices(source=source, output_dir=directory, base_year=test_year)
        report["artifacts"] = {path.name: file_hash(path) for path in sorted(directory.iterdir()) if path.is_file()}
        (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        bundle = output / run_name
        directory.rename(bundle)
    if publish:
        publish_bundle(bundle, ROOT / "data")
    print(json.dumps({"bundle": str(bundle), "model": selected.name, "test": measured,
                      "baseline": baseline, "published": publish}, ensure_ascii=False, indent=2), flush=True)
    return bundle, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "raw")
    parser.add_argument("--start-year", type=int, default=2020)
    parser.add_argument("--test-year", type=int, default=2026)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs")
    parser.add_argument("--publish", action="store_true", help="Обновить CSV сайта только после прохождения baseline-проверки")
    args = parser.parse_args(argv)
    try:
        run(args.raw_dir, args.start_year, args.test_year, args.output_dir, args.publish)
    except (ValueError, FileNotFoundError) as error:
        parser.exit(1, f"Ошибка ML-пайплайна: {error}\n")


if __name__ == "__main__":
    main()
