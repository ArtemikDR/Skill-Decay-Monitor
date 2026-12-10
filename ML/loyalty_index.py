# =============================================================================
# Модуль: ML/loyalty_index.py
# Назначение: Рассчитывает Loyalty Index и объединяет его с данными о распространённости технологий.
# Входные данные: ML/data/forecast_2027.csv и результат расчёта Adoption Index.
# Выходные данные: Таблица с показателями Adoption и Loyalty в каталоге ML/data.
# Зависимости: pandas, NumPy, модуль adoption_index.py и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from .adoption_index import calculate_adoption
else:
    from adoption_index import calculate_adoption


BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
SOURCE = DATA / "forecast_2027.csv"


def main(source=SOURCE, output_dir=DATA, base_year=2026):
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
    # 3. FINAL DECAY INDEX
    # =================================

    # Больший DI означает
    # более выраженные признаки
    # потенциального устаревания.
    #
    # Adoption: 15%
    # Momentum: 55%
    # Loyalty: 30%

    df["decay_index"] = (
        0.15 * (
            100 - df["adoption_index"]
        )
        + 0.55 * (
            100 - df["momentum_index"]
        )
        + 0.30 * (
            100 - df["loyalty_index"]
        )
    ).round(2)

    # Если Loyalty неизвестна,
    # Decay Index остаётся пустым.
    # Не подставляем фиктивный ноль.

    # =================================
    # 4. SAVE
    # =================================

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

    for col in (
        "needs_review",
        "audit_flags",
    ):
        if col in df.columns:
            columns.append(col)

    df[columns].to_csv(
        output_dir / f"sdm_indices_{base_year + 1}.csv",
        index=False,
        encoding="utf-8-sig",
    )

    print("=" * 50)
    print("SKILL DECAY MONITOR")
    print("FINAL INDEX CALCULATION")
    print("=" * 50)

    print(
        "Всего технологий:",
        len(df),
    )

    print(
        "Decay Index рассчитан:",
        df["decay_index"].notna().sum(),
    )

    print(
        "Средний Decay Index:",
        round(df["decay_index"].mean(), 2),
    )

    print(
        "\nСозданы файлы:"
    )

    print(
        str(output_dir / f"adoption_index_{base_year}.csv")
    )

    print(
        str(output_dir / f"sdm_indices_{base_year + 1}.csv")
    )

    return df[columns]


if __name__ == "__main__":
    main()
