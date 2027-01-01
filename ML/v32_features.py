"""Historical and relative features used by the v32+ classifiers."""
import numpy as np
import pandas as pd

from . import ensemble as b, momentum, forecast_extension as ext

REL_COLUMNS = ["prev", "long", "gap", "loyalty", "delta", "annual", "intentGrowth",
               "new_interest", "log_mentions", "log_answered", "logshare", "balance", "weighted", "z"]
HIST = ["hist_growth", "hist_decline", "hist_residual", "hist_residual_sd",
        "hist_last_growth", "hist_category_decline", "hist_category_growth", "hist_n",
        "hist_plan_adjusted", "hist_resid_last", "hist_growth_sd"]

def known_rows(year: int) -> pd.DataFrame:
    """All input features, historical outcomes and ranks are known before year."""
    waves, _, views = b.observations(year)
    ide = pd.read_csv(ext.SOURCE).query("category == 'IDE' and source_year < @year")
    waves = pd.concat([waves, ide], ignore_index=True)
    counts = pd.read_csv(b.DATA / "retained.csv").query("source_year < @year").copy()
    counts["retain_rate"] = counts.loyal / counts.answered
    geo = pd.concat([pd.read_csv(b.SOURCE / "geography.csv"),
                     pd.read_csv(b.DATA / "platforms.csv")], ignore_index=True)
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
    core = [momentum.site_population(x.query("category != 'IDE'")) if y >= 2023
            else x.query("category != 'IDE'") for y, x in a.groupby("source_year")]
    a = pd.concat(core + [ext.eligible(a.query("category == 'IDE'"))], ignore_index=True)
    next_wave = waves[b.KEYS + ["adoption"]].copy()
    next_wave.source_year -= 1
    d = a.merge(next_wave, on=b.KEYS, how="left", suffixes=("", "_next"), validate="1:1")
    d["target_year"] = d.source_year + 1
    d["growth"] = d.adoption_next / d.adoption - 1
    d["y"] = d.growth.lt(-.1).astype(int)
    current = d.target_year.eq(year)
    if not d.loc[current, "growth"].isna().all() or d.loc[d.growth.notna(), "target_year"].max() >= year:
        raise ValueError("Future outcome leaked into known observations")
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
    return d.replace([np.inf, -np.inf], np.nan)
