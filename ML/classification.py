"""Forecast RISING/STABLE/DECLINING directly; keep numeric regression separate."""
import argparse
import json
import platform
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.svm import SVC

from .pipeline import file_hash, rolling_folds, time_weights
from .status_features import build_dataset, feature_names
from .survey import LABELS, STATUS_LIMIT, read_year

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class StatusCandidate:
    name: str
    kind: str = "logistic"
    features: str = "history"
    regularization: float = 1.0
    balanced: bool = False
    half_life: float | None = None
    depth: int = 3
    iterations: int | None = None


def candidates():
    return [StatusCandidate("always_stable", kind="baseline"),
            *[StatusCandidate(f"logistic_{features}_C{c}_balanced{balanced}", features=features,
                              regularization=c, balanced=balanced)
              for features in ("basic", "intent", "history") for c in (.1, 1.0) for balanced in (False, True)],
            *[StatusCandidate(f"catboost_d{depth}_balanced{balanced}", kind="catboost", depth=depth,
                              balanced=balanced, half_life=2.0)
              for depth in (3, 5) for balanced in (False, True)],
            *[StatusCandidate(f"catboost_fixed200_d{depth}_balanced{balanced}", kind="catboost", depth=depth,
                              balanced=balanced, iterations=200)
              for depth in (3, 5) for balanced in (False, True)],
            *[StatusCandidate(f"catboost_unweighted_d{depth}", kind="catboost", depth=depth) for depth in (3, 5)],
            *[StatusCandidate(f"svm_{features}_C{c}_balanced{balanced}", kind="svm", features=features,
                              regularization=c, balanced=balanced)
              for features in ("basic", "history") for c in (.3, 3.0) for balanced in (False, True)],
            *[StatusCandidate(f"extra_trees_balanced{balanced}", kind="extra_trees", balanced=balanced, depth=6)
              for balanced in (False, True)]]


def _catboost(config, iterations):
    return CatBoostClassifier(iterations=iterations, depth=config.depth, learning_rate=.035,
                              l2_leaf_reg=20, loss_function="MultiClass", eval_metric="MultiClass",
                              auto_class_weights="Balanced" if config.balanced else None,
                              random_seed=42, thread_count=4, verbose=False, allow_writing_files=False)


def fit(config, rows):
    if rows.empty:
        raise ValueError("Empty status training set")
    if config.kind == "baseline":
        return None, None
    names = feature_names(config.features)
    if rows.actual_status.nunique() < 2:
        raise ValueError("Status training needs at least two classes")
    if config.kind == "catboost":
        iterations = 500 if config.iterations is None else config.iterations
        if config.iterations is None and rows.target_year.nunique() >= 2:
            last = rows.target_year.max()
            earlier, stopping = rows[rows.target_year < last], rows[rows.target_year == last]
            if set(stopping.actual_status) <= set(earlier.actual_status) and earlier.actual_status.nunique() >= 2:
                probe = _catboost(config, iterations)
                probe.fit(earlier[names], earlier.actual_status, cat_features=["category"],
                          sample_weight=time_weights(earlier, config.half_life),
                          eval_set=(stopping[names], stopping.actual_status), early_stopping_rounds=60, use_best_model=True)
                iterations = max(1, probe.tree_count_)
        model = _catboost(config, iterations)
        model.fit(rows[names], rows.actual_status, cat_features=["category"], sample_weight=time_weights(rows, config.half_life))
        return model, iterations
    numeric = [name for name in names if name != "category"]
    transform = ColumnTransformer([
        ("numeric", make_pipeline(SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True), StandardScaler()), numeric),
        ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["category"]),
    ])
    if config.kind == "logistic":
        estimator = LogisticRegression(C=config.regularization, class_weight="balanced" if config.balanced else None,
                                       max_iter=2000, random_state=42)
    elif config.kind == "extra_trees":
        estimator = ExtraTreesClassifier(n_estimators=250, max_depth=config.depth, min_samples_leaf=8,
                                         class_weight="balanced" if config.balanced else None, random_state=42, n_jobs=4)
    elif config.kind == "svm":
        folds = min(3, int(rows.actual_status.value_counts().min()))
        if folds < 2:
            raise ValueError("SVM calibration needs at least two samples per class")
        estimator = CalibratedClassifierCV(
            SVC(C=config.regularization, kernel="rbf", gamma="scale",
                class_weight="balanced" if config.balanced else None, random_state=42),
            method="sigmoid", cv=folds, ensemble=False)
    else:
        raise ValueError(f"Unknown status model: {config.kind}")
    model = make_pipeline(transform, estimator)
    model.fit(rows[names], rows.actual_status,
              **{f"{model.steps[-1][0]}__sample_weight": time_weights(rows, config.half_life)})
    return model, None


def predict_scores(config, model, rows):
    scores = np.zeros((len(rows), len(LABELS)))
    if config.kind == "baseline":
        scores[:, LABELS.index("STABLE")] = 1
    else:
        raw = model.predict_proba(rows[feature_names(config.features)])
        for index, label in enumerate(model.classes_):
            scores[:, LABELS.index(str(label))] = raw[:, index]
    return scores


def predict(config, model, rows):
    return np.asarray(LABELS)[predict_scores(config, model, rows).argmax(axis=1)]


def evaluate(actual, predicted):
    actual, predicted = np.asarray(actual), np.asarray(predicted)
    if not len(actual) or len(actual) != len(predicted) or not set(actual) <= set(LABELS) or not set(predicted) <= set(LABELS):
        raise ValueError("Invalid status labels")
    matrix = confusion_matrix(actual, predicted, labels=LABELS)
    n_declining = int((actual == "DECLINING").sum())
    return {"n": len(actual), "accuracy": float(accuracy_score(actual, predicted)),
            "balanced_accuracy": float(balanced_accuracy_score(actual, predicted)),
            "macro_f1": float(f1_score(actual, predicted, labels=LABELS, average="macro", zero_division=0)),
            "declining_recall": float(matrix[0, 0] / n_declining) if n_declining else None,
            "actual_counts": {label: int((actual == label).sum()) for label in LABELS},
            "predicted_counts": {label: int((predicted == label).sum()) for label in LABELS},
            "confusion_labels": LABELS, "confusion_matrix": matrix.tolist()}


def select(training, options=None):
    reports = []
    for config in candidates() if options is None else options:
        folds = []
        for earlier, following in rolling_folds(training):
            model, iterations = fit(config, earlier)
            folds.append({"training_target_years": sorted(map(int, earlier.target_year.unique())),
                          "validation_target_year": int(following.target_year.iloc[0]), "iterations": iterations,
                          **evaluate(following.actual_status, predict(config, model, following))})
        report = {"candidate": asdict(config), "folds": folds}
        for metric in ("accuracy", "balanced_accuracy", "macro_f1", "declining_recall"):
            values = [fold[metric] for fold in folds if fold[metric] is not None]
            report[f"mean_{metric}"] = float(np.mean(values)) if values else None
        reports.append(report)
        print(f"{config.name}: CV accuracy={report['mean_accuracy']:.3f}, F1={report['mean_macro_f1']:.3f}, balanced={report['mean_balanced_accuracy']:.3f}", flush=True)
    return choose(reports), reports


def choose(reports):
    baseline = next(report for report in reports if report["candidate"]["kind"] == "baseline")
    eligible = [report for report in reports if report["mean_macro_f1"] > baseline["mean_macro_f1"]
                and report["mean_balanced_accuracy"] > baseline["mean_balanced_accuracy"]
                and (report["mean_declining_recall"] or 0) > 0]
    best = max(eligible, key=lambda report: (report["mean_accuracy"], report["mean_macro_f1"])) if eligible else baseline
    return StatusCandidate(**best["candidate"])


def add_predictions(config, model, rows):
    result = rows.copy()
    scores = predict_scores(config, model, rows)
    result["classified_status"] = np.asarray(LABELS)[scores.argmax(axis=1)]
    for index, label in enumerate(LABELS):
        result[f"score_{label.lower()}"] = scores[:, index]
    return result


def save_verified(config, model, rows, directory, name):
    if config.kind == "baseline":
        path = directory / f"{name}.json"
        path.write_text(json.dumps({"kind": "baseline"}), encoding="utf-8")
        restored = None
    elif config.kind == "catboost":
        path = directory / f"{name}.cbm"
        model.save_model(str(path))
        restored = CatBoostClassifier().load_model(str(path))
    else:
        path = directory / f"{name}.joblib"
        joblib.dump(model, path)
        restored = joblib.load(path)
    if not path.stat().st_size:
        raise RuntimeError("Empty status model")
    np.testing.assert_allclose(predict_scores(config, model, rows), predict_scores(config, restored, rows), rtol=1e-10, atol=1e-12)
    return path.name


def compare_legacy(test, path):
    if not Path(path).exists():
        return None
    old = pd.read_csv(path)
    common = test.merge(old[["category", "skill", "actual_growth", "predicted_status"]],
                        on=["category", "skill"], suffixes=("", "_old"), validate="one_to_one")
    if not np.allclose(common.actual_growth, common.actual_growth_old):
        raise ValueError("Old and new cohorts have different targets")
    return {"n": len(common), "previous_model": evaluate(common.actual_status, common.predicted_status),
            "status_classifier": evaluate(common.actual_status, common.classified_status),
            "always_stable": evaluate(common.actual_status, np.repeat("STABLE", len(common)))}


def train(samples, forecast, sources, coverage, output, test_year=2026):
    if not samples.source_year.eq(samples.target_year - 1).all() or not forecast.source_year.eq(test_year).all():
        raise ValueError("Source years do not match the forecast horizon")
    training, test = samples[samples.target_year < test_year].copy(), samples[samples.target_year == test_year].copy()
    if test.empty:
        raise ValueError("Empty status test")
    selected, validation = select(training)
    print(f"Selected before the test: {selected.name}", flush=True)
    tested, test_iterations = fit(selected, training)
    test = add_predictions(selected, tested, test)
    measured = evaluate(test.actual_status, test.classified_status)
    baseline = evaluate(test.actual_status, np.repeat("STABLE", len(test)))
    final, final_iterations = fit(selected, samples[samples.target_year <= test_year])
    forecast = add_predictions(selected, final, forecast)
    report = {"schema_version": 1, "task": "next_year_status_classification", "test_year": test_year,
              "forecast_year": test_year + 1, "status_threshold": STATUS_LIMIT,
              "selected_candidate": asdict(selected), "features": feature_names(selected.features),
              "training_samples": len(training), "testing_samples": len(test),
              "evaluation_iterations": test_iterations, "final_iterations": final_iterations,
              "status_classifier": measured, "baseline_no_change": baseline,
              "legacy_common_cohort": compare_legacy(test, ROOT / "data/weighted_test_2026.csv"),
              "validation": validation, "sources": sources, "coverage": coverage,
              "versions": {name: version(name) for name in ("numpy", "pandas", "scikit-learn", "catboost", "joblib", "scipy")},
              "python": platform.python_version(),
              "code_hashes": {name: file_hash(Path(__file__).resolve().parent / name)
                              for name in ("classification.py", "status_features.py", "survey.py", "pipeline.py")},
              "limitations": ["2026 was inspected in prior experiments; this is a diagnostic holdout.",
                              "Class probabilities have not been calibrated on an independent future wave.",
                              "Status classification does not provide a numeric growth forecast.",
                              "Hyperparameters are selected on earlier waves, maximizing accuracy with macro-F1, balanced accuracy and declining-recall guards."]}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    run_name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with tempfile.TemporaryDirectory(dir=output, prefix=".status-") as temporary:
        directory = Path(temporary)
        report["evaluation_model_file"] = save_verified(selected, tested, test, directory, "evaluation_model")
        report["forecast_model_file"] = save_verified(selected, final, forecast, directory, "model")
        samples.to_csv(directory / "samples.csv", index=False)
        test.to_csv(directory / f"test_statuses_{test_year}.csv", index=False)
        forecast.to_csv(directory / f"status_forecast_{test_year+1}.csv", index=False)
        report["artifacts"] = {path.name: file_hash(path) for path in directory.iterdir()}
        (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        bundle = output / run_name
        directory.rename(bundle)
    print(json.dumps({"bundle": str(bundle), "classifier": measured, "baseline": baseline,
                      "common_cohort": report["legacy_common_cohort"]}, ensure_ascii=False, indent=2), flush=True)
    return bundle, report


def load_prepared(bundle):
    """Reuse verified aggregates; never reuse previous predictions as features."""
    bundle = Path(bundle)
    report = json.loads((bundle / "report.json").read_text(encoding="utf-8"))
    if report["task"] != "next_year_status_classification" or report["test_year"] != 2026:
        raise ValueError("Prepared status bundle must describe the 2026 diagnostic test")
    for name in ("samples.csv", "status_forecast_2027.csv"):
        if file_hash(bundle / name) != report["artifacts"][name]:
            raise ValueError(f"Prepared data checksum mismatch: {name}")
    samples = pd.read_csv(bundle / "samples.csv")
    forecast = pd.read_csv(bundle / "status_forecast_2027.csv")
    required = set(feature_names("history")) | {"category", "skill", "source_year"}
    if not required <= set(samples) or not required <= set(forecast):
        raise ValueError("Prepared status feature schema is incomplete")
    return samples, forecast, report["sources"], report["coverage"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "raw")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "status_runs")
    parser.add_argument("--prepared-bundle", type=Path, help="Reuse checksum-verified aggregates from a previous status run")
    args = parser.parse_args(argv)
    if args.prepared_bundle:
        samples, forecast, sources, coverage = load_prepared(args.prepared_bundle)
        train(samples, forecast, sources, coverage, args.output_dir)
        return
    years, sources = {}, []
    for year in range(2020, 2027):
        years[year], source = read_year(args.raw_dir, year)
        sources.append(source)
        print(f"Loaded {year}: {source['rows']} responses", flush=True)
    samples, forecast, coverage = build_dataset(years)
    train(samples, forecast, sources, coverage, args.output_dir)


if __name__ == "__main__":
    main()
