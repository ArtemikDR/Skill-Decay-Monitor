"""Experimental high-recall decline screening, not a replacement for v32 forecasts.

A decline is a >10% relative decrease in global Stack Overflow usage share.
The released v32 status and strict warning are preserved. This experiment
adds two separate monitoring tiers; it does not estimate Russian demand,
probability of unemployment, or a calibrated probability of decline.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from . import forecast_v25 as b, forecast_v27 as v27, forecast_extension as ext, forecast_v32 as v32

BASIC = [
    "adoption", "loyalty", "ratio", "balance", "logshare", "prev", "long",
    "delta", "intent", "intentGrowth", "new_interest", "log_mentions",
    "log_answered", "se", "gap", "annual", "half", "quarter", "recent",
    "sampleRisk", "z", "priorDown", "priorUp", "weighted", "retain_rate",
    "retain_delta", "geo_weighted", "geo_coverage",
]
REL_COLUMNS = ["prev", "long", "gap", "loyalty", "delta", "annual", "intentGrowth",
               "new_interest", "log_mentions", "log_answered", "logshare", "balance", "weighted", "z"]
HIST = ["hist_growth", "hist_decline", "hist_residual", "hist_residual_sd",
        "hist_last_growth", "hist_category_decline", "hist_category_growth", "hist_n",
        "hist_plan_adjusted", "hist_resid_last", "hist_growth_sd"]
KEY = ["target_year", "category", "skill"]
# Thresholds chosen in development 2024-25, not from the 2026 outcome.
# Conservative monitoring: at least 80% development recall, maximize precision.
MONITOR_THRESHOLD = 0.46439133718210224
# High sensitivity: at least 90% development recall, maximize precision.
SCREEN_THRESHOLD = 0.35833284202845417
# Near-total catch stress test: 100% development recall. Not a release policy.
STRESS_THRESHOLD = 0.1781745253437209
# A retrospective alternate stress candidate; not selected for release.
ALL_CATCH_THRESHOLD = 0.04413372674165085

def known_rows(year: int) -> pd.DataFrame:
    """All input features, historical outcomes and ranks are known before year."""
    waves, _, views = b.observations(year)
    ide = pd.read_csv(ext.SOURCE).query("category == 'IDE' and source_year < @year")
    waves = pd.concat([waves, ide], ignore_index=True)
    counts = pd.read_csv(b.DATA / "v30_retained.csv").query("source_year < @year").copy()
    counts["retain_rate"] = counts.loyal / counts.answered
    geo = pd.concat([pd.read_csv(b.SOURCE / "geography.csv"),
                     pd.read_csv(b.DATA / "v28_platforms.csv")], ignore_index=True)
    geo = geo.loc[geo.source_year < year]
    a = b.features(waves, views)
    a["gap"] = np.log(a.wanted / a.adoption)
    for col in REL_COLUMNS:
        a[col + "_rel"] = a[col] - a.groupby(["source_year", "category"])[col].transform("median")
    a = a.merge(counts[b.KEYS + ["retain_rate"]], on=b.KEYS, how="left", validate="1:1")
    old = counts[b.KEYS + ["retain_rate"]].copy()
    old.source_year += 1
    a = a.merge(old, on=b.KEYS, how="left", suffixes=("", "_old"), validate="1:1")
    a["retain_delta"] = a.retain_rate - a.retain_rate_old
    a = a.merge(geo[b.KEYS + ["median", "n"]], on=b.KEYS, how="left", validate="1:1")
    a["geo_weighted"] = a["median"] * a.n / (a.n + 3)
    a["geo_coverage"] = np.log1p(a.n)
    # The site's comparison population keeps primary categories over Platforms.
    core = [v27.site_population(x.query("category != 'IDE'")) if y >= 2023
            else x.query("category != 'IDE'") for y, x in a.groupby("source_year")]
    a = pd.concat(core + [ext.eligible(a.query("category == 'IDE'"))], ignore_index=True)
    next_wave = waves[b.KEYS + ["adoption"]].copy()
    next_wave.source_year -= 1
    d = a.merge(next_wave, on=b.KEYS, how="left", suffixes=("", "_next"), validate="1:1")
    d["target_year"] = d.source_year + 1
    d["growth"] = d.adoption_next / d.adoption - 1
    d["y"] = d.growth.lt(-.1).astype(int)
    for cat in sorted(d.category.unique()):
        d["is_" + cat] = d.category.eq(cat).astype(float)
    d = pd.concat([d, pd.DataFrame(np.nan, index=d.index, columns=HIST)], axis=1)
    observed = d[d.growth.notna()]
    for i, row in d.iterrows():
        hist = observed.loc[observed.target_year <= row.source_year]
        skill = hist.loc[hist.category.eq(row.category) & hist.skill.eq(row.skill)].sort_values("target_year")
        cat = hist.loc[hist.category.eq(row.category) & hist.target_year.ge(row.source_year - 1)]
        resid = np.log(skill.wanted / skill.adoption_next).dropna()
        if len(skill):
            d.loc[i, ["hist_growth", "hist_decline", "hist_last_growth", "hist_n", "hist_growth_sd"]] = [
                skill.growth.median(), (skill.y.sum() + 1) / (len(skill) + 4),
                skill.growth.iloc[-1], len(skill), skill.growth.std()]
        if len(resid):
            d.loc[i, ["hist_residual", "hist_residual_sd", "hist_resid_last", "hist_plan_adjusted"]] = [
                resid.median(), resid.std(), resid.iloc[-1], np.log(row.wanted / row.adoption) - resid.median()]
        if len(cat):
            d.loc[i, ["hist_category_decline", "hist_category_growth"]] = [cat.y.mean(), cat.growth.median()]
    current = d.target_year.eq(year)
    if not d.loc[current, "growth"].isna().all() or d.loc[d.growth.notna(), "target_year"].max() >= year:
        raise ValueError("Future outcome leaked into known observations")
    return d.replace([np.inf, -np.inf], np.nan)

def fit_scores(year: int) -> pd.DataFrame:
    d = known_rows(year)
    train = d.loc[d.target_year.ge(2019) & d.target_year.lt(year) & d.growth.notna()]
    current = d.loc[d.target_year.eq(year)].copy()
    relative = [c for c in d if c.endswith("_rel")] + ["category" + c for c in b.ALL] + ["devcategory" + c for c in b.ALL]
    rank = BASIC + relative + [c for c in d if c.startswith("is_")]
    def fit(cols, estimator, scale=False):
        cols = [c for c in cols if train[c].notna().any()]
        steps = [SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)]
        if scale:
            steps += [StandardScaler()]
        model = estimator if isinstance(estimator, CatBoostClassifier) else make_pipeline(*steps, estimator)
        with threadpool_limits(limits=2):
            model.fit(train[cols], train.y)
            return model.predict_proba(current[cols])[:, 1]
    forest = lambda: RandomForestClassifier(n_estimators=250, min_samples_leaf=8,
                   class_weight="balanced_subsample", random_state=42, n_jobs=2)
    current["monitor_score"] = fit(BASIC + HIST, forest())
    current["screen_score"] = fit(BASIC, forest())
    current["stress_score"] = fit(rank, LogisticRegression(C=.01, class_weight="balanced",
                                        max_iter=1000, random_state=42), scale=True)
    current["all_catch_score"] = fit(BASIC + relative, CatBoostClassifier(
        iterations=250, depth=3, learning_rate=.05, auto_class_weights="Balanced",
        verbose=False, thread_count=2, random_seed=42, allow_writing_files=False))
    return current[KEY + ["monitor_score", "screen_score", "stress_score", "all_catch_score"]].sort_values(KEY).reset_index(drop=True)

def combine(scores: pd.DataFrame, original: pd.DataFrame) -> pd.DataFrame:
    """Preserve strict and normal v32 results; broad flags are NOT classes."""
    d = original.merge(scores, on=KEY, how="left", validate="1:1")
    d["score_available"] = d.monitor_score.notna()
    existing = d.status.eq("DECLINING")
    d["monitor"] = existing | d.monitor_score.ge(MONITOR_THRESHOLD)
    d["screen"] = d.monitor | d.screen_score.ge(SCREEN_THRESHOLD)
    d["stress_test"] = existing | d.stress_score.ge(STRESS_THRESHOLD)
    d["all_catch_test"] = existing | d.all_catch_score.ge(ALL_CATCH_THRESHOLD)
    return d

def metrics(actual, prediction):
    actual, prediction = np.asarray(actual, bool), np.asarray(prediction, bool)
    tp = int((actual & prediction).sum()); fp = int((~actual & prediction).sum())
    fn = int((actual & ~prediction).sum())
    return dict(found=tp, false=fp, missed=fn, recall=tp/max(1, tp+fn), precision=tp/max(1,tp+fp))

def audit_baseline(year):
    waves = pd.read_csv(b.SOURCE / "survey.csv")
    extras = pd.read_csv(ext.SOURCE)
    return v32.audit(year, v32.previous.previous.predict(year), ext.predict(year, extras), extras, waves)

def audit(years=(2024, 2025, 2026), baseline_dir: Path | None = None):
    result=[]
    for year in years:
        # Calculate scores first. Only now join labels from the comparable retrospective.
        scores = fit_scores(year)
        actual = audit_baseline(year) if baseline_dir is None else pd.read_csv(baseline_dir / f"v32-audit-{year}.csv")
        merged = combine(scores, actual[KEY + ["status", "decline_alert", "observed"]])
        if not merged.score_available.all() or len(merged) != {2024:167,2025:117,2026:153}[year]:
            raise ValueError("Mismatched comparison population")
        result.append(merged)
    return pd.concat(result, ignore_index=True)

def summary(rows):
    result={}
    for label, data in [(str(y), x) for y,x in rows.groupby("target_year")] + [("all", rows)]:
        y = data.observed.eq("DECLINING")
        result[label] = {
            "n":len(data), "actual_declines":int(y.sum()),
            "strict_v32":metrics(y, data.decline_alert.eq(True)),
            "status_v32":metrics(y, data.status.eq("DECLINING")),
            **{name:metrics(y,data[name]) for name in ("monitor", "screen", "stress_test", "all_catch_test")}
        }
    return result

def release_experiment():
    original = pd.read_csv(v32.OUTPUT)
    original["target_year"] = 2027
    d=combine(fit_scores(2027), original)
    # Unvalidated 2026-only additional categories retain v32 status, no risk score.
    d.loc[~d.score_available, ["monitor", "screen", "stress_test", "all_catch_test"]] = False
    return d[["category","skill","target_year","status","decline_alert","score_available",
              "monitor_score","screen_score","monitor","screen"]]

def main() -> None:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export-dir", type=Path, default=Path("experiments/decline-v33"))
    p.add_argument("--baseline-dir",type=Path,help="Optional cached v32 audit tables from the same source/version")
    args=p.parse_args(); args.export_dir.mkdir(parents=True,exist_ok=True)
    rows=audit(baseline_dir=args.baseline_dir)
    report=summary(rows)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    rows.to_csv(args.export_dir/"historical_evaluation.csv",index=False)
    (args.export_dir/"metrics.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    release_experiment().to_csv(args.export_dir/"2027_experimental_watchlist.csv",index=False)

if __name__=="__main__":
    main()
