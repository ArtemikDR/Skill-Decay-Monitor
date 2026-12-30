# =============================================================================
# Модуль: ML/forecast_v27.py
# Назначение: Годовой прогноз по опросам, проверка спадов и величины изменения доли.
# Входные данные: ML/data/v25, год выпуска и контрольные таблицы прошлых лет.
# Выходные данные: Проверка прогнозов по годам и сверка индексов на 2027 год.
# Зависимости: requirements-ml.txt, forecast_v25.py, loyalty_index.py.
# Версия: 1.0
# =============================================================================
"""Проверка Вехи без изменения исходных формул Adoption, Momentum, Loyalty и Decay Index."""

import argparse
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.metrics import f1_score

if __package__:
    from . import forecast_v25 as base, loyalty_index
else:
    import forecast_v25 as base
    import loyalty_index


OUTPUT = base.DATA / "forecast_2027_v27.csv"
KEYS = base.KEYS
PAIR = base.PAIR
LABELS = base.LABELS
DUPLICATES = {"Nix", "Supabase"}


def training_rows(year, platforms=False):
    """Помечаем переход из t в t+1 только при наличии обеих волн до даты прогноза."""
    waves, _, views = base.observations(year)
    a = base.features(waves, views)
    if not platforms:
        a = a.loc[a.category != "Platforms"].copy()
    a["gap"] = np.log((a.wanted + .001) / (a.adoption + .001))
    a["lag"] = a.prev.clip(-.7, .7)
    a["new"] = a.lag.isna().astype(float)
    cols = ["gap", "logshare", "loyalty", "new_interest", "lag", "new", "log_mentions"]
    group = ["category", "source_year"]
    for field in cols:
        a[field + "_rel"] = a[field] - a.groupby(group)[field].transform("median")
    following = a[KEYS + ["adoption"]].copy()
    following.source_year -= 1
    train = a.merge(following, on=KEYS, suffixes=("", "_next"), validate="1:1")
    train = train.loc[train.source_year >= 2018].copy()
    totals = train.groupby(group)[["adoption", "adoption_next"]].sum()
    train = train.join(np.log(totals.adoption_next / totals.adoption).rename("shift"), on=group)
    train["target"] = np.log(train.adoption_next / train.adoption)
    current = a.loc[a.source_year == year - 1].copy()
    if train.source_year.max() + 1 >= year or "adoption_next" in current:
        raise ValueError("Нарушена временная граница обучения")
    return train, current, cols + [name + "_rel" for name in cols]


def regression(year, platforms=False):
    train, current, fields = training_rows(year, platforms)
    extended = fields + ["long", "annual", "half", "intentGrowth", "intent", "weighted", "z"]
    residual = train.target - train["shift"]

    def estimate(names, target):
        model = ExtraTreesRegressor(n_estimators=120, min_samples_leaf=6, random_state=42, n_jobs=2)
        model.fit(train[names].fillna(0), target.clip(-.6, .6))
        return model.predict(current[names].fillna(0))

    result = current[KEYS + ["loyalty"]].copy()
    result["relative"] = estimate(fields, residual)
    result["amplitude"] = estimate(extended, np.expm1(residual).abs())
    return result.loc[result.category.eq("Platforms") == platforms]


def predict(year, votes=None, platform_geography=None):
    if votes is None:
        votes = base.base_predictions(year)
    primary = base.apply_geography(votes, year)
    platforms = votes.loc[votes.category == "Platforms"].copy()
    if platform_geography is None:
        platforms["status"] = platforms.forecast
    else:
        if len(platforms) != len(platform_geography) or not platform_geography.source_year.eq(year-1).all():
            raise ValueError("Год или состав наблюдений GitHub не совпадает с платформами")
        platforms = base.median1(platforms, platform_geography)
    data = pd.concat([primary, platforms], ignore_index=True)
    numeric = pd.concat([regression(year), regression(year, True)], ignore_index=True)
    data = data.merge(numeric, on=KEYS, how="outer", validate="1:1", indicator=True)
    if not data._merge.eq("both").all() or not data.status.isin(LABELS).all():
        raise ValueError("Несовпадение компонентов прогноза")
    # Положительное относительное движение не подтверждает предупреждение о спаде.
    data["previous"] = data.status
    cancel = (data.relative >= 0) & data.status.eq("DECLINING")
    data.loc[cancel, "status"] = "STABLE"
    margin = (data.RISING - data.DECLINING) / 72
    geo = (data["median"] * data.n / (data.n + 3)).fillna(0).clip(-.5, .5)
    veto = (margin.abs() >= .5) & data.forecast.eq("STABLE")
    signal = (margin + geo).clip(-1, 1).mask(veto | cancel, 0)
    # Слабое согласие голосов сильнее уменьшает оценку. Амплитуда учится отдельно.
    data["predicted_growth"] = signal * signal.abs() * data.amplitude
    data["predicted_growth"] = np.minimum(data.predicted_growth, 1 / data.adoption - 1)
    data["predicted_status"] = np.select(
        [data.predicted_growth < -.1, data.predicted_growth > .1],
        ["DECLINING", "RISING"], default="STABLE")
    data["target_year"] = year
    return data.drop(columns=["_merge"])


def scores(rows):
    actual = rows.adoption_next / rows.adoption - 1
    error = 100 * (rows.predicted_growth - actual)
    declines = rows.status == "DECLINING"
    truth = rows.observed == "DECLINING"
    return dict(n=len(rows), F1=100*f1_score(rows.observed, rows.status, average="macro", labels=LABELS,
                                             zero_division=0),
                accuracy=100*rows.status.eq(rows.observed).mean(), MAE=error.abs().mean(),
                RMSE=np.sqrt((error**2).mean()), baseline=100*actual.abs().mean(),
                found=int((declines & truth).sum()), actual=int(truth.sum()), false=int((declines & ~truth).sum()))


def report(label, rows):
    result = scores(rows)
    print(label, " ".join(f"{key}={value:.4f}" if isinstance(value, float) else f"{key}={value}"
                          for key, value in result.items()), flush=True)


def site_population(data):
    """Фиксируем категорию до сравнения с будущим. Основная категория имеет приоритет над Platforms."""
    names = data.skill.str.casefold()
    existing = names[data.category != "Platforms"]
    keep = ~((data.category == "Platforms") & names.isin(existing))
    result = data.loc[keep].copy()
    if result.skill.str.casefold().duplicated().any():
        raise ValueError("Повтор технологий в исходной выдаче")
    return result


def audit(predictor=predict):
    all_waves = pd.read_csv(base.SOURCE / "survey.csv")
    reference = pd.read_csv(base.SOURCE / "reference.csv")
    core, platforms, site = [], [], []
    for year, (issued, seen, additional, common) in base.SAMPLES.items():
        data = predictor(year)
        issued_site = site_population(data)
        actual = base.observed(year, issued_site, all_waves)
        if (len(issued_site),len(actual)) != {2024:(140,134), 2025:(146,101), 2026:(141,132)}[year]:
            raise ValueError(f"{year} — изменился охват без повторов")
        # На сайт поставляем проценты с двумя знаками после запятой.
        actual["predicted_growth"] = (100*actual.predicted_growth).round(2)/100
        report(f"{year} site {len(actual)}/{len(issued_site)}", actual)
        site.append(actual)
        mask = data.category.eq("Platforms")
        primary = base.observed(year, data[~mask], all_waves)
        extra = base.observed(year, data[mask], all_waves)
        if (sum(~mask), len(primary), sum(mask), len(extra)) != (issued, seen, additional, common):
            raise ValueError(f"{year} — изменился охват")
        base.verify_archive(year, primary.assign(status=primary.previous), reference)
        report(f"{year} core", primary)
        report(f"{year} platforms", extra)
        core.append(primary)
        platforms.append(extra)
    report("2024–2026 core", pd.concat(core))
    report("2024–2026 platforms", pd.concat(platforms))
    report("2024–2026 all", pd.concat(core + platforms))
    report("2024–2026 site 367/427", pd.concat(site))


def release(data):
    """Для повторов оставляем прежнюю категорию, ранг платформ считаем до удаления повторов."""
    if (len(data) != 169 or data.duplicated(PAIR).any() or not data.source_year.eq(2026).all()
            or not data.target_year.eq(2027).all()
            or set(data.loc[data.skill.duplicated(), "skill"]) != DUPLICATES
            or not data.status.isin(LABELS).all()):
        raise ValueError("Изменился состав выпуска 2027")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "forecast.csv"
        data.to_csv(path, index=False)
        with redirect_stdout(StringIO()):
            indices = loyalty_index.main(path, directory, 2026)
    result = indices.merge(data[PAIR + ["status"]], on=PAIR, validate="1:1")
    result = site_population(result)
    if len(result) != 167 or result.skill.str.casefold().duplicated().any() or result.isna().any().any():
        raise ValueError("Неполные индексы")
    return result.sort_values(PAIR).to_csv(index=False, lineterminator="\n")


def main(predictor=predict, output=OUTPUT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Повторить годовые проверки перед сверкой выпуска")
    parser.add_argument("--export", type=Path, help="Сохранить результат в новый CSV, не перезаписывая файлы")
    args = parser.parse_args()
    if args.check:
        audit(predictor)
    data = predictor(2027)
    body = release(data)
    print("2027", sha256(body.encode()).hexdigest(), flush=True)
    if args.export:
        with args.export.open("x", encoding="utf-8", newline="") as stream:
            stream.write(body)
    elif output.read_text(encoding="utf-8-sig") != body:
        raise ValueError("Выпуск не совпал с пересчётом. Файлы не изменены.")
    else:
        print("Индексы и статусы совпали с пересчётом.")


if __name__ == "__main__":
    main()
