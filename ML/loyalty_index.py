# =============================================================================
# Модуль: ML/loyalty_index.py
# Назначение: Рассчитывает Loyalty Index и объединяет его с данными о распространённости технологий.
# Входные данные: Промежуточный CSV и результат расчёта Adoption Index.
# Выходные данные: Таблица с показателями Adoption и Loyalty в каталоге ML/data.
# Зависимости: pandas, NumPy, модуль adoption_index.py и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

from pathlib import Path

import numpy as np
import pandas as pd

from .adoption_index import calculate_adoption
from .decay_score import score


def main(source, output_dir, base_year=2026):
    source, output_dir = Path(source), Path(output_dir)

    # Получаем Adoption Index
    # из первого файла.
    adoption = calculate_adoption(source=source, output_dir=output_dir, base_year=base_year)

    df = pd.read_csv(
        source,
        encoding="utf-8-sig",
    )

    required = {
        "category",
        "skill",
        "loyalty",
        "predicted_growth",
        "predicted_status",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"В прогнозе нет столбцов: {missing}"
        )

    for col in (
        "loyalty",
        "predicted_growth",
    ):
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce",
        )

    if (
        not np.isfinite(df["predicted_growth"]).all()
        or (df["predicted_growth"] < -1).any()
    ):
        raise ValueError(
            "Некорректный прогноз Momentum"
        )

    if not df["loyalty"].dropna().between(
        0, 1
    ).all():
        raise ValueError(
            "Некорректные значения Loyalty"
        )

    # Проверяем согласованность статусов
    # с числовым прогнозом Momentum.
    growth = df["predicted_growth"]

    expected_status = np.select(
        [
            growth < -0.10,
            growth > 0.10,
        ],
        [
            "DECLINING",
            "RISING",
        ],
        default="STABLE",
    )

    if not np.array_equal(
        expected_status,
        df["predicted_status"].to_numpy(),
    ):
        raise ValueError(
            "Статусы не совпадают "
            "с прогнозом Momentum"
        )

    # Объединяем по названию
    # и категории технологии.
    df = df.merge(
        adoption,
        on=["category", "skill"],
        how="left",
        validate="one_to_one",
    )

    # =================================
    # 1. LOYALTY INDEX
    # =================================

    # Доля использующих технологию,
    # которые хотят продолжать
    # её использовать.
    #
    # Доля уже рассчитана
    # по исходным анкетам.

    df["loyalty_index"] = (
        df["loyalty"] * 100
    ).round(2)

    # =================================
    # 2. MOMENTUM INDEX
    # =================================

    # Преобразуем относительный
    # прогноз роста в шкалу 0-100.
    #
    # -20% роста -> индекс 0
    #   0% роста -> индекс 50
    # +20% роста -> индекс 100

    df["momentum_index"] = (
        (0.5 + df["predicted_growth"] / 0.4)
        .clip(0, 1)
        .mul(100)
        .round(2)
    )

    df["momentum_growth_pct"] = (
        df["predicted_growth"] * 100
    ).round(2)

    # =================================
    # Веса выпуска применяются к округлённым компонентам.
    df["decay_index"] = df.apply(score, axis=1)

    columns = [
        "category",
        "skill",
        "predicted_status",
        "adoption_share_pct",
        "adoption_index",
        "loyalty_index",
        "momentum_growth_pct",
        "momentum_index",
        "decay_index",
    ]

    return df[columns]
