# =============================================================================
# Модуль: ML/forecast_v25.py
# Назначение: Воспроизведение ансамбля v12 и поправки median1 из опыта v25.
# Входные данные: Годовые агрегаты опросов, просмотров и GitHub из ML/data/v25.
# Выходные данные: Статусы технологий на 2027 год для сайта и контроль прошлых лет.
# Зависимости: NumPy, pandas, SciPy, scikit-learn, threadpoolctl.
# Версия: 1.0
# =============================================================================
"""Прогноз направления изменения доли пользователей. Формулы индексов не затрагиваются."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from scipy.stats import norm
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

DATA = Path(__file__).resolve().parent / "data"
SOURCE = DATA / "v25"
RELEASE = "f4cd2459a61fdf35d4a8d02e2398bb83c1f301b69cab960a5e4ea9fabe3ffc35"
OUTPUT = DATA / "status_2027_v25.csv"
KEYS = ["source_year", "category", "skill"]
LABELS = np.array(["DECLINING", "STABLE", "RISING"])
BASE = ["loyalty", "ratio", "balance", "logshare", "prev"]
EXTENDED = BASE + ["long", "delta", "intent", "intentGrowth"]
VIEWS = ["annual", "half", "quarter", "recent"]
ALL = EXTENDED + VIEWS
RISK = ["sampleRisk", "z", "priorDown", "priorUp", "priorFlat", "intentZ", "weighted"]


def prefixed(prefix, columns):
    return [prefix + name for name in columns]


SETS = {
    "base": BASE, "views": BASE + VIEWS,
    "category": prefixed("category", BASE), "year": prefixed("year", BASE),
    "categoryLong": prefixed("category", EXTENDED), "categoryViews": prefixed("category", ALL),
    "yearViews": prefixed("year", ALL), "hybrid": BASE + prefixed("category", BASE),
    "center": prefixed("devcategory", EXTENDED), "centerViews": prefixed("devyear", ALL),
}


def observations(year, source=SOURCE):
    """Отсекаем будущие волны до вычисления признаков, рангов и весов."""
    waves = pd.read_csv(source / "survey.csv")
    waves = waves.loc[waves.source_year < year].copy()
    pairs = pd.read_csv(source / "transitions.csv")
    pairs = pairs.loc[pairs.target_year < year].copy()
    views = pd.read_csv(source / "views.csv")
    views = views.loc[views.month <= (year - 1) * 100 + 11]
    if (waves.duplicated(KEYS).any() or views.duplicated(["skill", "month"]).any()
            or waves.source_year.max() != year - 1 or pairs.target_year.max() != year - 1
            or not (pairs.target_year == pairs.source_year + 1).all()):
        raise ValueError("Проверьте годы и уникальность исходных наблюдений")
    return waves, pairs, views.set_index(["skill", "month"]).views.to_dict()


def view_features(db, name, year):
    # Два последовательных интервала, последний месяц — ноябрь исходной волны.
    months = (divmod(year * 12 + 11 - 24 + j, 12) for j in range(24))
    raw = np.array([db.get((name, y * 100 + m + 1), np.nan) for y, m in months])
    if not np.isfinite(raw).all() or raw.min() < 100:
        return [np.nan] * 4
    logs = np.log(raw)
    delta = logs[12:] - logs[:12]
    return [np.median(delta), np.median(delta[-6:]), np.median(delta[-3:]),
            np.median(logs[18:]) - np.median(logs[12:18])]


def features(a, db):
    a = a.copy()
    a["ratio"] = a.wanted / a.adoption
    a["balance"] = (1 - a.adoption) * a.new_interest / a.adoption + a.loyalty - 1
    a["logshare"] = np.log(a.adoption)
    a["se"] = np.sqrt(1 / np.expm1(a.log_mentions) - 1 / np.expm1(a.log_answered))
    for lag in (1, 2):
        history = a[KEYS + ["logshare", "loyalty", "ratio", "wanted", "se"]].copy()
        history.source_year += lag
        a = a.merge(history, on=KEYS, how="left", suffixes=("", f"_{lag}"), validate="1:1")
    a["prev"] = a.logshare - a.logshare_1
    a["long"] = (a.logshare - a.logshare_2) / 2
    a["delta"] = a.loyalty - a.loyalty_1
    a["intent"] = a.ratio - a.ratio_1
    a["intentGrowth"] = np.log(a.wanted / a.wanted_1)
    a = a.replace([np.inf, -np.inf], np.nan)
    a[VIEWS] = [view_features(db, row.skill, row.source_year) for row in a.itertuples()]
    for label, groups in (("category", ["source_year", "category"]), ("year", ["source_year"])):
        group = a.groupby(groups)
        a[prefixed(label, ALL)] = group[ALL].rank(pct=True)
        a[prefixed("dev" + label, ALL)] = a[ALL] - group[ALL].transform("median")
    a["sampleRisk"] = 2 * norm.sf(.1 / (a.se * np.sqrt(2)))
    pair_se = np.hypot(a.se, a.se_1)
    a["z"] = a.prev / pair_se
    a["priorDown"] = norm.cdf((np.log(.9) - a.prev) / pair_se)
    a["priorUp"] = norm.sf((np.log(1.1) - a.prev) / pair_se)
    a["priorFlat"] = 1 - a.priorDown - a.priorUp
    a["intentZ"] = np.log(a.ratio) / a.se
    a["weighted"] = a.prev / (1 + (pair_se / .1) ** 2)
    return a


def uncertainty(transitions, annual):
    rng = np.random.default_rng(42)

    def sample(year, category, skill):
        row = annual.loc[(year, category, skill)]
        n, m = round(np.expm1(row.log_answered)), round(np.expm1(row.log_mentions))
        if abs(m / n - row.adoption) >= 1e-8:
            raise ValueError("Число ответов не соответствует доле")
        return rng.beta(m + .5, n - m + .5, size=5000)

    result = []
    for row in transitions.itertuples():
        before = sample(row.source_year, row.category, row.skill)
        ratio = sample(row.target_year, row.category, row.skill) / before
        result.append([np.mean(ratio < .9), np.mean((ratio >= .9) & (ratio <= 1.1)), np.mean(ratio > 1.1)])
    return np.array(result)


def scaler():
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler())


def direct_votes(train, current, probabilities):
    y = train.actual_status.to_numpy()
    confidence = (probabilities * (y[:, None] == LABELS)).sum(axis=1)

    def fit(fields, method, algo):
        pipeline = scaler()
        data = pipeline.fit_transform(train[fields].replace([np.inf, -np.inf], np.nan))
        target = pipeline.transform(current[fields].replace([np.inf, -np.inf], np.nan))
        if method == "soft":
            data = np.repeat(data, 3, axis=0)
            labels = np.tile(LABELS, len(y))
            weight = probabilities.ravel().copy()
        else:
            labels = y
            weight = confidence ** 2 if method == "confidence" else np.ones(len(y))
        for label in LABELS:
            weight[labels == label] *= len(y) / (3 * weight[labels == label].sum())
        if algo == "LR":
            model = LogisticRegression(C=.25, max_iter=500)
        else:
            model = ExtraTreesClassifier(n_estimators=128, min_samples_leaf=18 if method == "soft" else 6,
                                         random_state=42, n_jobs=2)
        if method == "plain":
            return model.set_params(class_weight="balanced").fit(data, labels).predict(target)
        return model.fit(data, labels, sample_weight=weight).predict(target)

    for name, fields in SETS.items():
        for algo in ("LR", "ET"):
            yield fit(fields, "plain", algo)
            if name in ("category", "yearViews", "center", "views"):
                for method in ("confidence", "soft"):
                    yield fit(fields, method, algo)
                for extra in (RISK[:1], RISK):
                    yield fit(fields + extra, "plain", algo)


def assigned_votes(train, current):
    labels = np.sort(LABELS)
    counts = pd.crosstab(train.target_year, train.actual_status, normalize="index")[labels]
    all_prob = []
    for name in ("category", "yearViews", "center", "base", "ensemble"):
        if name == "ensemble":
            prob = np.mean(all_prob, axis=0)
        else:
            fields = SETS[name]
            trees = ExtraTreesClassifier(n_estimators=256, min_samples_leaf=6, random_state=42,
                                         n_jobs=2, class_weight="balanced")
            pipe = make_pipeline(scaler(), trees)
            prob = pipe.fit(train[fields], train.actual_status).predict_proba(current[fields])
            if not np.array_equal(pipe.classes_, labels):
                raise ValueError("В обучении представлены не все классы")
            all_prob.append(prob)
        yield labels[prob.argmax(axis=1)]
        for prior in (counts.median().values, np.ones(3), counts.mean().values):
            ideal = prior / prior.sum() * len(current)
            quota = ideal.astype(int)
            quota[np.argsort(quota - ideal)[:len(current) - quota.sum()]] += 1
            slots = np.repeat(np.arange(3), quota)
            _, col = linear_sum_assignment(-np.log(np.clip(prob[:, slots], 1e-8, 1)))
            yield labels[slots[col]]


def base_status(row, annual):
    history = annual.xs((row.category, row.skill), level=["category", "skill"]).sort_index()
    errors = [np.log(history.loc[j, "wanted"] / history.loc[j + 1, "adoption"]) for j in history.index
              if j + 1 in history.index and history.loc[j, "wanted"] > 0]
    diff = row.RISING - row.DECLINING
    answer = "STABLE" if abs(diff) < 36 else "RISING" if diff > 0 else "DECLINING"
    if len(errors) >= 3 and history.loc[row.source_year, "wanted"] > 0:
        adjusted = np.expm1(np.log(history.loc[row.source_year, "wanted"] / row.adoption) - np.median(errors))
        if (adjusted < -.1 and answer == "RISING") or (adjusted > .1 and answer == "DECLINING"):
            return "STABLE"
    return answer


def median1(base, geo):
    """Версия v25. Медиана логарифма изменения доли активных разработчиков по странам."""
    joined = base.merge(geo, on=KEYS, validate="1:1", how="left")
    if (joined.n.isna().any() or (joined.n < 0).any()
            or not np.isfinite(joined.loc[joined.n > 0, "median"]).all()):
        raise ValueError("Неполный срез GitHub")
    signal = joined["median"].fillna(0) * joined.n / (joined.n + 3)
    margin = (joined.RISING - joined.DECLINING) / 72
    score = margin + signal.clip(-.5, .5)
    veto = (margin.abs() >= .5) & (joined.forecast == "STABLE")
    joined["status"] = np.select([veto, score >= .5, score <= -.5], ["STABLE", "RISING", "DECLINING"],
                                 default="STABLE")
    return joined


def base_predictions(year, source=SOURCE):
    waves, pairs, db = observations(year, source)
    a = features(waves, db)
    annual = a.set_index(KEYS)
    past = pairs.merge(a, on=KEYS, how="left", suffixes=("_expected", ""), validate="1:1")
    if not np.allclose(past.adoption_expected, past.adoption):
        raise ValueError("Не совпадают базовые доли")
    mask = past.target_year >= 2019
    train = past.loc[mask]
    current = a[a.source_year == year - 1].reset_index(drop=True)
    # Сохраняем последовательность генератора исходного эксперимента до фильтрации.
    probabilities = uncertainty(past, annual)[mask]
    with threadpool_limits(limits=1):
        votes = np.array([*direct_votes(train, current, probabilities), *assigned_votes(train, current)])
    if votes.shape != (72, len(current)):
        raise ValueError("Неполный ансамбль")
    result = current[KEYS + ["adoption"]].copy()
    for label in LABELS:
        result[label] = (votes == label).sum(axis=0)
    result["forecast"] = [base_status(row, annual) for row in result.itertuples()]
    return result


def apply_geography(result, year, source=SOURCE):
    # Все 4 категории нужны для назначения классов v12. Поправка проверена только на трёх.
    result = result.loc[result.category != "Platforms"]
    geo = pd.read_csv(source / "geography.csv")
    result = median1(result, geo.loc[geo.source_year == year - 1])
    result["target_year"] = year
    return result


def predict(year, source=SOURCE):
    return apply_geography(base_predictions(year, source), year, source)


# Размеры исходных и сопоставимых выборок зафиксированы до повторной проверки.
SAMPLES = {2024: (117, 111, 23, 23), 2025: (120, 92, 27, 10), 2026: (100, 100, 42, 33)}
PAIR = ["category", "skill"]


def observed(year, issued, waves):
    """Факт строим из двух волн и соединяем с уже рассчитанными прогнозами."""
    if not issued.source_year.eq(year-1).all():
        raise ValueError("Неверный год выдачи")
    future = waves.loc[waves.source_year == year, PAIR + ["adoption"]]
    result = issued.merge(future, on=PAIR, validate="1:1", suffixes=("", "_next"))
    growth = result.adoption_next / result.adoption - 1
    if not np.isfinite(growth).all():
        raise ValueError("Некорректная доля использования")
    result["observed"] = np.select([growth < -.1, growth > .1], ["DECLINING", "RISING"], default="STABLE")
    return result


def verify_archive(year, result, reference):
    expected = reference.loc[reference.year == year]
    checked = result.merge(expected, on=PAIR, how="outer", suffixes=("", "_ref"), validate="1:1", indicator=True)
    if (len(checked) != SAMPLES[year][1] or not checked["_merge"].eq("both").all()
            or not checked.observed.equals(checked.truth)
            or not checked.forecast.equals(checked.forecast_ref)
            or not checked.status.equals(checked.median1)):
        raise ValueError(f"{year} — расхождение с архивом v25")
    return checked


def report_score(year, model, observed, predicted, size):
    score = f1_score(observed, predicted, average="macro", labels=LABELS, zero_division=0)
    correct = ((observed == "DECLINING") & (predicted == "DECLINING")).sum()
    print(f"{year}  {model}  n={len(observed)}/{size}  Macro F1={score:.4%}  "
          f"accuracy={(observed == predicted).mean():.4%}  declining={correct}/{(observed == 'DECLINING').sum()}  "
          f"false alarms={(predicted == 'DECLINING').sum()-correct}", flush=True)


def backtest():
    reference = pd.read_csv(SOURCE / "reference.csv")
    waves = pd.read_csv(SOURCE / "survey.csv")
    if len(reference) != sum(counts[1] for counts in SAMPLES.values()):
        raise ValueError("Неполный контрольный набор v25")
    for year, sizes in SAMPLES.items():
        base = base_predictions(year)
        result = apply_geography(base, year)
        # На платформах проверяем только исходный ансамбль, без поправки GitHub.
        candidates = base.loc[base.category == "Platforms"]
        platform = observed(year, candidates, waves)
        common = observed(year, result, waves)
        if (len(result), len(common), len(candidates), len(platform)) != sizes:
            raise ValueError(f"{year} — изменился охват проверки")
        checked = verify_archive(year, common, reference)
        report_score(year, "v25", checked.observed, checked.status, len(result))
        report_score(year, "Platforms v12", platform.observed, platform.forecast, len(candidates))


def publish_local(result):
    indices = pd.read_csv(DATA / "sdm_indices_2027.csv")
    catalog = pd.MultiIndex.from_frame(indices[["category", "skill"]])
    predicted = pd.MultiIndex.from_frame(result[["category", "skill"]])
    if not predicted.is_unique or not catalog.is_unique or set(predicted) != set(catalog):
        raise ValueError("Прогноз не совпадает с каталогом Вехи")
    fields = KEYS + ["target_year", "DECLINING", "STABLE", "RISING", "forecast", "n", "status"]
    body = result[fields].sort_values(["category", "skill"]).to_csv(index=False, lineterminator="\n")
    # Не подменяем уже проверенный выпуск при расхождении окружения или исходных данных.
    if sha256(body.encode()).hexdigest() != RELEASE:
        raise ValueError("Результат не совпадает с зафиксированной версией 2027. Таблица сайта сохранена.")
    if OUTPUT.exists() and OUTPUT.read_text(encoding="utf-8") == body:
        print("Прогноз уже актуален.")
        return
    with NamedTemporaryFile(dir=DATA, mode="w", encoding="utf-8", newline="", delete=False) as handle:
        handle.write(body)
    os.replace(handle.name, OUTPUT)
    print(OUTPUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Проверить прошлые годы перед пересчётом")
    args = parser.parse_args()
    if args.check:
        backtest()
    result = predict(2027)
    print("2027", result.status.value_counts().to_dict(), flush=True)
    publish_local(result)


if __name__ == "__main__":
    main()
