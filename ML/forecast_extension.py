# =============================================================================
# Модуль: ML/forecast_extension.py
# Назначение: Перенос годового прогноза на новые категории инструментов.
# Входные данные: Дополнительные агрегаты опросов, исходные обучающие переходы.
# Выходные данные: Индексы по исходным формулам, проверка переноса на редакторах.
# Зависимости: requirements-ml.txt, ML.forecast_v25, ML.forecast_v27, ML.forecast_v29.
# Версия: 1.0
# =============================================================================
"""Дополнительные категории не меняют обучающие выборки и ранги прежних технологий."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor
from threadpoolctl import threadpool_limits

if __package__:
    from . import forecast_v25 as base, forecast_v27 as evaluation, forecast_v29 as previous
else:
    import forecast_v25 as base
    import forecast_v27 as evaluation
    import forecast_v29 as previous


SOURCE = base.DATA / "v30_extra.csv"
# Не выдаём индекс отдельного продукта за результат группы ответов.
SKIP = {
    "IDE": {"Jupyter Notebook/JupyterLab"},
    "CodeTest": {"Canary", "Graphite", "Postman / Newman", "SonarQube / SonarCloud"},
    "EntSearch": {"Elastic / Elasticsearch / Elastic Enterprise Search",
                  "Google Cloud Search / Vertex AI Search"},
    "KnowMgmt": {"Google Workspace / Google Drive / Google Docs", "Stack Internal / Stack Overflow for Teams"},
    "SecOps": {"Datadog"},
}


def numeric(year: int, candidates: pd.DataFrame) -> pd.DataFrame:
    """Регрессия исходной модели с платформами, без обучения на новой категории."""
    train, _, fields = evaluation.training_rows(year, True)
    a = candidates.copy()
    a["gap"] = np.log((a.wanted + .001) / (a.adoption + .001))
    a["lag"] = a.prev.clip(-.7, .7)
    a["new"] = a.lag.isna().astype(float)
    cols = [f for f in fields if not f.endswith("_rel")]
    for field in cols:
        a[field + "_rel"] = a[field] - a.groupby("category")[field].transform("median")
    extended = fields + ["long", "annual", "half", "intentGrowth", "intent", "weighted", "z"]
    residual = train.target - train["shift"]

    def estimate(names, target):
        reg = ExtraTreesRegressor(n_estimators=120, min_samples_leaf=6, random_state=42, n_jobs=2)
        reg.fit(train[names].fillna(0), target.clip(-.6, .6))
        return reg.predict(a[names].fillna(0))

    a["relative"] = estimate(fields, residual)
    a["amplitude"] = estimate(extended, np.expm1(residual).abs())
    return a


def predict(year: int, extra: pd.DataFrame) -> pd.DataFrame:
    """На вход берём только уже вышедшие опросы, намерения и просмотры."""
    waves, pairs, views = base.observations(year)
    history = extra.loc[extra.source_year < year].copy()
    if history.empty or history.source_year.max() != year-1 or history.duplicated(base.KEYS).any():
        raise ValueError("Нарушена полнота или дата дополнительной выборки")
    known = base.features(waves, views)
    annual = known.set_index(base.KEYS)
    past = pairs.merge(known, on=base.KEYS, how="left", suffixes=("_expected", ""), validate="1:1")
    mask = past.target_year >= 2019
    train = past.loc[mask]
    probs = base.uncertainty(past, annual)[mask]
    # Годовые ранги в новых категориях сохраняют контекст основного опроса.
    a = base.features(pd.concat([waves, history], ignore_index=True), views)
    current = a.loc[a.source_year.eq(year-1) & a.category.isin(history.category)].reset_index(drop=True)
    with threadpool_limits(limits=1):
        votes = np.array([*base.direct_votes(train,current,probs), *base.assigned_votes(train,current)])
        data = numeric(year, current)
    if votes.shape != (72, len(current)):
        raise ValueError("Неполное голосование")
    for label in base.LABELS:
        data[label] = (votes == label).sum(axis=0)
    archive = history.set_index(base.KEYS)
    data["forecast"] = [base.base_status(row, archive) for row in data.itertuples()]
    cancel = data.forecast.eq("DECLINING") & data.relative.ge(0)
    data["status"] = data.forecast.mask(cancel, "STABLE")
    margin = (data.RISING - data.DECLINING) / 72
    signal = margin.mask((margin.abs().ge(.5) & data.forecast.eq("STABLE")) | cancel, 0)
    data["predicted_growth"] = np.minimum(signal * signal.abs() * data.amplitude, 1 / data.adoption - 1)
    # При переносе берём медиану ансамбля, относительного прогноза и нулевого роста.
    # Когда направления противоположны, числовое изменение равно нулю.
    data["predicted_growth"] = np.median(
        [data.predicted_growth, np.expm1(data.relative), np.zeros(len(data))], axis=0)
    data["predicted_status"] = np.select(
        [data.predicted_growth < -.1, data.predicted_growth > .1],
        ["DECLINING", "RISING"], default="STABLE")
    data["target_year"] = year
    return previous.confirm_growth(year, data, history)


def eligible(data: pd.DataFrame) -> pd.DataFrame:
    drop = [(row.category in SKIP and row.skill in SKIP[row.category]) for row in data.itertuples()]
    return data.loc[~np.asarray(drop, dtype=bool)].copy()


def audit(extra: pd.DataFrame) -> list[pd.DataFrame]:
    panels = []
    for year in (2024, 2025, 2026):
        result = eligible(predict(year, extra))
        observed = base.observed(year, result, extra)
        observed["predicted_growth"] = (100 * observed.predicted_growth).round(2) / 100
        if len(observed) != {2024: 33, 2025: 16, 2026: 21}[year]:
            raise ValueError(f"{year} — изменился состав проверки редакторов")
        evaluation.report(f"{year} extra {len(observed)}/{len(result)}", observed)
        panels.append(observed)
    evaluation.report("2024–2026 extra", pd.concat(panels))
    return panels


def release(data: pd.DataFrame) -> pd.DataFrame:
    if data.category.nunique()!=len(SKIP) or not data.source_year.eq(2026).all() or set(data.category)!=set(SKIP):
        raise ValueError("Состав дополнительных категорий не соответствует 2026 году")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "forecast.csv"
        columns = base.PAIR + ["adoption", "loyalty", "predicted_growth", "predicted_status"]
        data[columns].to_csv(path, index=False)
        with redirect_stdout(StringIO()):
            indices = evaluation.loyalty_index.main(path, directory, 2026)
    result = indices.merge(data[base.PAIR + ["status"]], on=base.PAIR, validate="1:1")
    result = eligible(result)
    if len(result) != 118 or result.skill.str.casefold().duplicated().any() or result.isna().any().any():
        raise ValueError("Пропуск или повтор в дополнительных категориях")
    return result.sort_values(base.PAIR)
