"""Check the frozen v32+ release, optionally scoring it on the next survey."""
import argparse
import hashlib
from io import StringIO
import json
import math
from pathlib import Path

import pandas as pd

from dashboard.services import forecast
from ML.survey import MIN_MENTIONS, read_year, status
from scripts.build_survey_extension import FIELDS, read_extra

KEYS = ["category", "skill"]
SOURCES = {
    "sources/survey.csv": "5a1afe3b5e17aa0cbb9069d7317520fc27704dbdbc3a8c358b88fc4b9da60b40",
    "extra.csv": "fc7e82a33926991b4272852a73641ba9cf7ac7067a2edf3048586222e3e0d095",
    "llm.csv": "55fa07558c9d15b20a48380b225d4292c47df2693e536b6c2d2b7db4ea27b979",
}
SOURCE_2026 = "ad520b4d5d71f240141e63f0d6f81a3b1898cbdc69efe9ea985496533b15fc2c"


def catalog():
    """Use the original shares before rounding, keeping the exact published population."""
    frames = []
    for name, checksum in SOURCES.items():
        text = (forecast.DATA / name).read_text(encoding="utf-8-sig")
        if hashlib.sha256(text.encode()).hexdigest() != checksum:
            raise ValueError(f"Changed survey aggregates in {name}")
        table = pd.read_csv(StringIO(text))
        frames.append(table.loc[table.source_year.eq(2026), KEYS + ["adoption"]])
    original = pd.concat(frames, ignore_index=True)
    data = pd.DataFrame(forecast.current()).merge(original, on=KEYS, how="left", validate="1:1")
    if len(data) != forecast.CATALOG_SIZE or not data.adoption.between(0, 1, inclusive="right").all():
        raise ValueError("Incomplete 2026 baseline")
    data["growth"] = data.momentum_growth_pct.astype(float) / 100
    return data


def evaluate_catalog(issued, outcomes):
    if issued.duplicated(KEYS).any() or not issued.status.isin(forecast.LABELS).all():
        raise ValueError("Invalid or duplicated forecast")
    result = {}
    for name, group in (("combined", issued), ("extra", issued[issued.category.isin(forecast.EXTENSION)])):
        unknown, actual, estimates, predicted, alerts = [], [], [], [], []
        unknown_declines = 0
        for row in group.itertuples():
            key = row.category, row.skill
            item = outcomes.get(key)
            if item is None or item["mentions"] < MIN_MENTIONS:
                unknown.append([*key, "missing" if item is None else "low_count"])
                unknown_declines += int(row.status == "DECLINING")
                continue
            if not math.isfinite(item["mentions"]) or not 0 < item["adoption"] <= 1:
                raise ValueError("Invalid survey outcome")
            actual.append(round(item["adoption"] / row.adoption - 1, 12))
            estimates.append(row.growth)
            predicted.append(row.status)
            alerts.append(str(getattr(row, "decline_alert", 0)) == "1")
        result[name] = counts = dict(issued=len(group), matched=len(actual), unavailable=unknown,
                                     unknown_declines=unknown_declines)
        if not actual:
            continue
        truth = pd.Series(actual).map(status)
        declines = truth.eq("DECLINING")
        alert = pd.Series(alerts)
        counts["strict_alerts"] = dict(confirmed=int((declines & alert).sum()),
                                      false=int((~declines & alert).sum()), missed=int((declines & ~alert).sum()))
        counts["mae_pp"] = 100 * (pd.Series(actual) - estimates).abs().mean()
        counts["baseline_mae_pp"] = 100 * pd.Series(actual).abs().mean()
        counts["methods"] = {}
        for model, calls in ((forecast.CURRENT_VERSION, pd.Series(predicted)), ("stable", pd.Series("STABLE", index=truth.index))):
            metrics = {"accuracy": float(calls.eq(truth).mean())}
            for label in forecast.LABELS:
                hit = int((truth.eq(label) & calls.eq(label)).sum())
                real, called = int(truth.eq(label).sum()), int(calls.eq(label).sum())
                metrics[label] = dict(found=hit, missed=real-hit, false=called-hit, real=real, predicted=called,
                                      recall=hit/real if real else None, precision=hit/called if called else None,
                                      f1=2*hit/(real+called) if real+called else 0.)
            metrics["macro_f1"] = sum(metrics[k]["f1"] for k in forecast.LABELS) / 3
            counts["methods"][model] = metrics
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=forecast.DATA.parent / "raw")
    parser.add_argument("--evaluate", action="store_true", help="Only after confirming the 2027 survey data")
    parser.add_argument("--questions", type=Path, help="Сверенная карта дополнительных вопросов 2027 в JSON")
    args = parser.parse_args()
    if args.questions and not args.evaluate:
        parser.error("--questions requires --evaluate")
    issued = catalog()
    history = forecast.history()
    report = dict(model=forecast.CURRENT_VERSION, target_year=2027, release=forecast.CURRENT_SHA,
                  counts=issued.status.value_counts().to_dict(), status="snapshots_checked",
                  checked_2026=len(history), correct_2026=sum(r["observed"] == r["predicted"] for r in history.values()))
    if args.evaluate:
        future, source = read_year(args.raw, 2027)
        if source["sha256"] == SOURCE_2026 or not set(issued.category) - forecast.EXTENSION <= {c for c, _ in future}:
            raise ValueError("Expected new survey with all primary categories")
        if args.questions:
            mapping = json.loads(args.questions.read_text(encoding="utf-8-sig"))
            if (not isinstance(mapping, dict) or not mapping or not set(mapping) <= forecast.EXTENSION
                    or any(not isinstance(v, str) or not v.strip() for v in mapping.values())
                    or len(set(mapping.values())) != len(mapping)):
                raise ValueError("Invalid 2027 extra question names")
            for row in read_extra(args.raw, 2027, mapping):
                item = dict(zip(FIELDS, row))
                future[item["category"], item["skill"]] = {
                    "adoption": item["adoption"], "mentions": round(math.expm1(item["log_mentions"]))}
        report.update(status="evaluated", sha256=source["sha256"], catalog=evaluate_catalog(issued, future))
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
