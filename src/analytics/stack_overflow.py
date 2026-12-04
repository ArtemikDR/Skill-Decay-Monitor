"""Reproducible, source-separated benchmark from the Stack Overflow Developer Survey."""
from collections import defaultdict
from hashlib import file_digest
from pathlib import Path
import math

import pandas as pd

from src.analytics.metrics_calculator import MetricsCalculator

YEARS = (2023, 2024, 2025)
REVISION = "9dd5c163b7ec09ce5503f711c37a99dbd80ff3c7"
CHECKSUMS = {
    2023: "828874a3cf0fa1bbb4c3da6a87e5822b8563bbc04b21f9869479480dbcff410c",
    2024: "7f2c2dbf6989d00b80a7351de4bb3af4b52b21cc52d5c947891bbc4f4e5cbe49",
    2025: "2d1f65308877282edfb4470520eabbc08cb499118432a3dcec6a66c086aa2baa",
}
CATEGORIES = {
    "LanguageHaveWorkedWith": "Языки",
    "DatabaseHaveWorkedWith": "Базы данных",
    "PlatformHaveWorkedWith": "Облако и платформы",
    "WebframeHaveWorkedWith": "Веб-технологии",
}
SOURCE = "https://survey.stackoverflow.co/"
PROFILE = "Профессиональные разработчики, США"
MIN_ANSWERED = 200
MIN_PAID = 30
COLUMNS = ["category", "skill", "year", "answered", "mentions", "paid",
           "median_usd", "share", "paid_share"]
REQUIRED = ["ResponseId", "Country", "MainBranch", "ConvertedCompYearly", *CATEGORIES]


def source_url(year):
    return f"https://media.githubusercontent.com/media/StackExchange/Survey/{REVISION}/packages/archive/{year}/results.csv"


def aggregate_year(path: Path, year: int):
    """The denominator is the number who answered the exact technology question."""
    raw = pd.read_csv(path, usecols=REQUIRED, low_memory=False)
    cohort = raw.loc[
        raw["Country"].eq("United States of America")
        & raw["MainBranch"].eq("I am a developer by profession")
    ].drop_duplicates("ResponseId").copy()
    salary = pd.to_numeric(cohort["ConvertedCompYearly"], errors="coerce")
    cohort["annual_usd"] = salary.where(salary.gt(0) & salary.lt(float("inf")))
    records = []
    for field, category in CATEGORIES.items():
        counts = defaultdict(int)
        pay = defaultdict(list)
        answered = paid_answered = 0
        for technology_list, annual_usd in zip(cohort[field], cohort["annual_usd"]):
            if not isinstance(technology_list, str):
                continue
            technologies = {x.strip() for x in technology_list.split(";") if x.strip() and x.strip() != "NA"}
            if not technologies:
                continue
            answered += 1
            has_salary = pd.notna(annual_usd)
            if has_salary:
                paid_answered += 1
            for technology in technologies:
                counts[technology] += 1
                if has_salary:
                    pay[technology].append(annual_usd)
        for name, count in sorted(counts.items()):
            # Do not publish medians from small groups even if present in the source.
            paid = len(pay[name])
            median = pd.Series(pay[name], dtype=float).median() if paid >= MIN_PAID else None
            records.append({
                "category": category, "skill": name, "year": year,
                "answered": answered, "mentions": count, "paid": paid,
                "median_usd": median, "share": count / answered,
                "paid_share": paid / paid_answered if paid_answered else None,
            })
    return records, {"all_responses": len(raw), "cohort_responses": len(cohort),
                     "cohort_with_compensation": int(cohort["annual_usd"].notna().sum())}


def verify_source(path, year):
    with path.open("rb") as file:
        observed = file_digest(file, "sha256").hexdigest()
    if observed != CHECKSUMS[year]:
        raise ValueError(f"{year}: SHA-256 исходного CSV не совпал с опубликованным снимком.")
    return observed


def _index(pay_growth, ratio, salary_weight):
    return MetricsCalculator.index_from_changes(pay_growth, ratio, salary_weight)


def _wilson(count, total):
    """Descriptive 95% Wilson interval for a proportion in a single wave."""
    p = count / total
    z = 1.96
    d = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / d
    radius = z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2)) / d
    return max(0.0, center - radius), min(1.0, center + radius)


def usage_signal(early_count, early_total, late_count, late_total):
    early_low, early_high = _wilson(early_count, early_total)
    late_low, late_high = _wilson(late_count, late_total)
    if late_low > early_high:
        return "Выше в выборке"
    if late_high < early_low:
        return "Ниже в выборке"
    return "Интервалы пересекаются"


def benchmark_table(aggregates):
    """Only rating rows covering all three surveys; weight/missingness checks are separate."""
    records = []
    for (category, skill), period in aggregates.groupby(["category", "skill"], sort=True):
        period = period.sort_values("year")
        complete = (tuple(period["year"]) == YEARS and (period["answered"] >= MIN_ANSWERED).all()
                    and (period["paid"] >= MIN_PAID).all() and period["median_usd"].notna().all())
        if not complete:
            continue
        lo, hi = period.iloc[0], period.iloc[-1]
        pay_growth = (hi.median_usd / lo.median_usd - 1) * 100
        share_ratio = hi.share / lo.share
        index = _index(pay_growth, share_ratio, 0.6)
        label = MetricsCalculator._classify_skill(index)
        alternative_50 = _index(pay_growth, share_ratio, 0.5)
        alternative_70 = _index(pay_growth, share_ratio, 0.7)
        paid_only = _index(pay_growth, hi.paid_share / lo.paid_share, 0.6)
        assert all(math.isfinite(x) for x in (index, alternative_50, alternative_70, paid_only))
        records.append({
            "category": category, "skill": skill, "decay_index": round(index, 3),
            "classification": label,
            "usage_signal": usage_signal(lo.mentions, lo.answered, hi.mentions, hi.answered),
            "share_start_pct": round(lo.share * 100, 2),
            "share_end_pct": round(hi.share * 100, 2), "share_change_pp": round((hi.share-lo.share)*100, 2),
            "salary_growth_pct": round(pay_growth, 2),
            "paid_start": int(lo.paid), "paid_end": int(hi.paid),
            "index_50_50": round(alternative_50, 3), "index_70_30": round(alternative_70, 3),
            "index_paid_only": round(paid_only, 3),
            "weight_sensitive": any(MetricsCalculator._classify_skill(x) != label
                                    for x in (alternative_50, alternative_70)),
            "salary_missingness_sensitive": MetricsCalculator._classify_skill(paid_only) != label,
        })
    return pd.DataFrame.from_records(records, columns=[
        "category", "skill", "decay_index", "classification", "usage_signal", "share_start_pct", "share_end_pct",
        "share_change_pp", "salary_growth_pct", "paid_start", "paid_end", "index_50_50",
        "index_70_30", "index_paid_only", "weight_sensitive", "salary_missingness_sensitive",
    ]).sort_values(["decay_index", "skill"], ascending=[False, True])
