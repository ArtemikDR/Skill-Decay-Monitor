"""Read comparable survey aggregates without treating missing questions as zero."""
import csv
import hashlib
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

MIN_MENTIONS = 20
STATUS_LIMIT = 0.10
LABELS = ["DECLINING", "STABLE", "RISING"]
ALIASES = {
    "React.js": "React", "Vue.js": "Vue", "AWS": "Amazon Web Services (AWS)",
    "Google Cloud Platform": "Google Cloud",
}
MISSING = {"", "NA", "N/A", "NAN", "NULL"}
NON_SKILLS = {"other", "other (please specify)", "other, please specify", "none",
              "none of these", "none of the above"}
CATEGORIES = {
    "Languages": (["LanguageHaveWorkedWith", "LanguagesHaveWorkedWith", "LanguageWorkedWith"],
                  ["LanguageWantToWorkWith", "LanguagesWantToWorkWith", "LanguageDesireNextYear"]),
    "Databases": (["DatabaseHaveWorkedWith", "DatabasesHaveWorkedWith", "DatabaseWorkedWith"],
                  ["DatabaseWantToWorkWith", "DatabasesWantToWorkWith", "DatabaseDesireNextYear"]),
    "Web": (["WebframeHaveWorkedWith", "WebFrameworkHaveWorkedWith", "WebframeworkHaveWorkedWith", "WebframeWorkedWith"],
            ["WebframeWantToWorkWith", "WebFrameworkWantToWorkWith", "WebframeworkWantToWorkWith", "WebframeDesireNextYear"]),
    "Platforms": (["PlatformHaveWorkedWith", "PlatformsHaveWorkedWith", "CloudPlatHaveWorkedWith", "PlatformWorkedWith"],
                  ["PlatformWantToWorkWith", "PlatformsWantToWorkWith", "CloudPlatWantToWorkWith", "PlatformDesireNextYear"]),
}
SHARE_FEATURES = ["category", "adoption", "wanted", "loyalty", "new_interest", "want_gap",
                  "previous_log_growth", "previous_growth_available"]
COUNT_FEATURES = ["log_mentions", "log_answered", "log_loyalty_n"]


def status(growth):
    return "RISING" if growth > STATUS_LIMIT else "DECLINING" if growth < -STATUS_LIMIT else "STABLE"


def parse_skills(value, aliases=None):
    value = (value or "").strip()
    if value.upper() in MISSING:
        return None
    # An explicit 'None of these' is an answer; a blank field is not.
    aliases = ALIASES if aliases is None else {**ALIASES, **aliases}
    return {aliases.get(s.strip(), s.strip()) for s in value.split(";")
            if s.strip().upper() not in MISSING and s.strip().casefold() not in NON_SKILLS}


def find_file(raw, year):
    raw = Path(raw)
    for path in (raw / f"{year}.txt", raw / f"{year}.csv", raw / str(year) / "survey_results_public.csv"):
        if path.is_file():
            return path
    raise FileNotFoundError(f"Нет исходных анкет за {year}: ожидается {raw / f'{year}.txt'} или .csv")


def read_year(raw, year, categories=None, aliases=None):
    path = find_file(raw, year)
    csv.field_size_limit(10_000_000)
    totals, paired = Counter(), Counter()
    used, desired, used_paired, loyal, new_want = (Counter() for _ in range(5))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames or []
        first = lambda options: next((x for x in options if x in headers), None)
        columns = {cat: (first(have), first(want)) for cat, (have, want) in (CATEGORIES if categories is None else categories).items() if first(have)}
        if not columns:
            raise ValueError(f"{path}: не найдены столбцы технологий (проверьте CSV, не Git LFS указатель)")
        valid = first(["valid_response", "ValidResponse", "validResponse"])
        rows = 0
        for row in reader:
            if valid and str(row.get(valid, "")).strip().lower() not in {"1", "true", "yes"}:
                continue
            rows += 1
            for category, (have_col, want_col) in columns.items():
                have = parse_skills(row.get(have_col), aliases)
                if have is None:
                    continue
                totals[category] += 1
                used.update((category, s) for s in have)
                want = parse_skills(row.get(want_col), aliases) if want_col else None
                if want is None:
                    continue
                paired[category] += 1
                desired.update((category, s) for s in want)
                used_paired.update((category, s) for s in have)
                loyal.update((category, s) for s in have & want)
                new_want.update((category, s) for s in want - have)
    annual = {}
    for key, count in sorted(used.items()):
        category, skill = key
        both, users = paired[category], used_paired[key]
        nonusers = both - users
        annual[key] = {
            "category": category, "skill": skill, "adoption": count / totals[category],
            "wanted": desired[key] / both if both >= MIN_MENTIONS else np.nan,
            "loyalty": loyal[key] / users if users >= MIN_MENTIONS else np.nan,
            "new_interest": new_want[key] / nonusers if nonusers >= MIN_MENTIONS else np.nan,
            "mentions": count, "answered": totals[category], "loyalty_n": users,
        }
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    metadata = {"year": year, "file": str(path.resolve()), "sha256": checksum,
                "rows": rows, "columns": columns, "answered": dict(totals), "technologies": len(annual)}
    return annual, metadata


def make_features(info, previous=None):
    available = previous is not None and previous["mentions"] >= MIN_MENTIONS and previous["adoption"] > 0
    return {
        **{name: info[name] for name in ("category", "adoption", "wanted", "loyalty", "new_interest")},
        "want_gap": info["wanted"] - info["adoption"],
        "previous_log_growth": np.log(info["adoption"] / previous["adoption"]) if available else np.nan,
        "previous_growth_available": int(available),
        "log_mentions": np.log1p(info["mentions"]), "log_answered": np.log1p(info["answered"]),
        "log_loyalty_n": np.log1p(info["loyalty_n"]),
    }


def create_samples(years):
    rows, coverage = [], []
    for target_year in sorted(years):
        if target_year - 1 not in years:
            continue
        current, future = years[target_year - 1], years[target_year]
        counts = Counter()
        for key, info in sorted(current.items()):
            if info["mentions"] < MIN_MENTIONS:
                counts["insufficient_current_mentions"] += 1
                continue
            following = future.get(key)
            if following is None:
                counts["missing_in_next_survey"] += 1
                continue
            if following["mentions"] < MIN_MENTIONS:
                counts["insufficient_next_mentions"] += 1
                continue
            growth = following["adoption"] / info["adoption"] - 1
            rows.append({**make_features(info, years.get(target_year - 2, {}).get(key)),
                         "skill": key[1], "source_year": target_year - 1, "target_year": target_year,
                         "actual_growth": growth, "actual_status": status(growth),
                         "target_log_growth": np.log1p(growth)})
            counts["included"] += 1
        coverage.append({"target_year": target_year, **counts})
    if not rows:
        raise ValueError("Нет сопоставимых годовых пар с достаточным числом упоминаний")
    return pd.DataFrame(rows), coverage


def make_forecast_rows(years):
    latest = max(years)
    return pd.DataFrame([{**make_features(info, years.get(latest - 1, {}).get(key)), "skill": key[1]}
                         for key, info in sorted(years[latest].items()) if info["mentions"] >= MIN_MENTIONS])
