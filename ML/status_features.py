"""Features for direction classification, computed from the source year or earlier."""
import numpy as np
import pandas as pd

from .survey import MIN_MENTIONS, SHARE_FEATURES, create_samples, make_forecast_rows

INTENT_FEATURES = ["log_adoption", "log_wanted_ratio", "log_expected_flow", "loyalty_gap"]
HISTORY_FEATURES = ["growth_lag2", "growth_lag3", "growth_acceleration", "growth_mean3",
                    "growth_std3", "history_count", "log_growth_2y", "peer_growth",
                    "relative_growth", "adoption_rank", "loyalty_rank", "interest_rank"]


def feature_names(mode):
    if mode not in {"basic", "intent", "history"}:
        raise ValueError(f"Unknown feature set: {mode}")
    return SHARE_FEATURES + (INTENT_FEATURES if mode != "basic" else []) + (HISTORY_FEATURES if mode == "history" else [])


def _growth(years, key, year):
    current, previous = years.get(year, {}).get(key), years.get(year - 1, {}).get(key)
    if any(row is None or row["mentions"] < MIN_MENTIONS or row["adoption"] <= 0 for row in (current, previous)):
        return np.nan
    return np.log(current["adoption"] / previous["adoption"])


def extra_features(years):
    rows = []
    for year in sorted(years):
        wave = []
        for key, info in sorted(years[year].items()):
            if info["mentions"] < MIN_MENTIONS:
                continue
            adoption, wanted = info["adoption"], info["wanted"]
            flow = adoption * info["loyalty"] + (1 - adoption) * info["new_interest"]
            growth = [_growth(years, key, year - lag) for lag in range(3)]
            known = [value for value in growth if np.isfinite(value)]
            old = years.get(year - 2, {}).get(key)
            row = {"source_year": year, "category": key[0], "skill": key[1],
                   "log_adoption": np.log(adoption),
                   "log_wanted_ratio": np.log((wanted + .001) / (adoption + .001)),
                   "log_expected_flow": np.log((flow + .001) / (adoption + .001)),
                   "loyalty_gap": info["loyalty"] - 1,
                   "growth_lag2": growth[1], "growth_lag3": growth[2],
                   "growth_acceleration": growth[0] - growth[1],
                   "growth_mean3": float(np.mean(known)) if known else np.nan,
                   "growth_std3": float(np.std(known)) if len(known) >= 2 else np.nan,
                   "history_count": len(known),
                   "log_growth_2y": np.log(adoption / old["adoption"]) if old is not None and old["mentions"] >= MIN_MENTIONS else np.nan,
                   "_growth": growth[0], "_adoption": adoption, "_loyalty": info["loyalty"]}
            wave.append(row)
        if not wave:
            continue
        frame = pd.DataFrame(wave)
        categories = frame.groupby("category")
        # Normalize among ALL technologies observed in the source wave, including
        # ones missing from later surveys. Future survival must not affect ranks.
        frame["peer_growth"] = categories["_growth"].transform("median")
        frame["relative_growth"] = frame._growth - frame.peer_growth
        for name, source in [("adoption_rank", "_adoption"), ("loyalty_rank", "_loyalty"), ("interest_rank", "log_wanted_ratio")]:
            frame[name] = categories[source].rank(pct=True)
        rows.append(frame.drop(columns=["_growth", "_adoption", "_loyalty"]))
    if not rows:
        raise ValueError("No technologies available for status features")
    return pd.concat(rows, ignore_index=True)


def build_dataset(years):
    samples, coverage = create_samples(years)
    features = extra_features(years)
    keys = ["source_year", "category", "skill"]
    samples = samples.merge(features, on=keys, validate="many_to_one")
    forecast = make_forecast_rows(years).assign(source_year=max(years))
    forecast = forecast.merge(features, on=keys, validate="one_to_one")
    return samples, forecast, coverage
