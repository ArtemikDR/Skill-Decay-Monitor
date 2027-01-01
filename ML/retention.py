# =============================================================================
# Модуль: ML/retention.py
# Назначение: Сверка сигнала с лояльной аудиторией и расширение годового прогноза.
# Входные данные: Выпуск v29, агрегаты опросов и пять дополнительных категорий.
# Выходные данные: Проверка направлений, величины изменений, индексы на 2027 год.
# Зависимости: requirements-ml.txt, intent.py, forecast_extension.py.
# Версия: 1.0
# =============================================================================
"""Контроль исходного набора и переноса на новые категории ведётся отдельно."""


import numpy as np
import pandas as pd

from . import intent as previous, forecast_extension as extension


base = previous.base
evaluation = previous.evaluation
COUNTS = base.DATA / "retained.csv"


def confirm_direction(year: int, issued: pd.DataFrame, raw: pd.DataFrame) -> pd.DataFrame:
    """Сравнение двух последовательных долей среди ответивших о работе с технологией."""
    if issued.empty or not issued.source_year.eq(year-1).all():
        raise ValueError("Неверная дата прогноза")
    counts = raw.loc[raw.source_year.isin([year-2, year-1])].copy()
    if (counts.duplicated(base.KEYS).any() or counts.answered.le(0).any()
            or not counts.loyal.between(0, counts.answered).all()
            or not np.isfinite(counts[["loyal", "answered"]]).all().all()
            or not counts[["loyal", "answered"]].mod(1).eq(0).all().all()):
        raise ValueError("Некорректные данные о лояльной аудитории")
    counts["rate"] = counts.loyal / counts.answered
    counts["variance"] = counts.rate * (1 - counts.rate) / counts.answered
    now = counts[counts.source_year.eq(year-1)]
    before = counts[counts.source_year.eq(year-2)][base.PAIR + ["rate", "variance"]]
    rows = issued[base.KEYS + ["status"]].merge(now, on=base.KEYS, how="left", validate="1:1", sort=False)
    if rows.rate.isna().any():
        raise ValueError("Неполные данные по текущему опросу")
    rows = rows.merge(before, on=base.PAIR, how="left", suffixes=("", "_prev"), validate="1:1", sort=False)
    direction = rows.status.map({"RISING": 1, "STABLE": 0, "DECLINING": -1})
    delta = direction * (rows.rate - rows.rate_prev)
    # Ориентир для шума двух опросов. Не является оценкой доверия к прогнозу.
    limit = 1.96 * np.sqrt(rows.variance + rows.variance_prev)
    result = issued.copy()
    result.loc[(delta < -limit).to_numpy(), "status"] = "STABLE"
    return result


def predict(year: int) -> pd.DataFrame:
    return confirm_direction(year, previous.predict(year), pd.read_csv(COUNTS))
