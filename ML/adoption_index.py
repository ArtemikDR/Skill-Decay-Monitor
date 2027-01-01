# =============================================================================
# Модуль: ML/adoption_index.py
# Назначение: Рассчитывает Adoption Index по распространённости технологий внутри их категорий.
# Входные данные: Промежуточный CSV с прогнозными долями технологий.
# Выходные данные: Таблица с рассчитанным Adoption Index в каталоге ML/data.
# Зависимости: pandas и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

from pathlib import Path
import pandas as pd

def calculate_adoption(source, output_dir, base_year=2026):
    source, output_dir = Path(source), Path(output_dir)
    if not source.exists():
        raise FileNotFoundError(
            f"Не найден {source}"
        )

    df = pd.read_csv(
        source,
        encoding="utf-8-sig",
    )

    required = {
        "category",
        "skill",
        "adoption",
    }

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Нет столбцов: {missing}"
        )

    if df.duplicated(
        ["category", "skill"]
    ).any():
        raise ValueError(
            "Найдены повторяющиеся технологии"
        )

    df["adoption"] = pd.to_numeric(
        df["adoption"],
        errors="coerce",
    )

    if (
        df["adoption"].isna().any()
        or not df["adoption"].between(0, 1).all()
    ):
        raise ValueError(
            "Некорректные данные Adoption"
        )

    # Реальная распространённость
    # среди ответивших на вопрос.
    df["adoption_share_pct"] = (
        df["adoption"] * 100
    ).round(2)

    # Нормализация внутри категории.
    # Чем выше распространённость
    # относительно других технологий,
    # тем выше Adoption Index.
    df["adoption_index"] = (
        df.groupby("category")["adoption"]
        .rank(method="average", pct=True)
        .mul(100)
        .round(2)
    )

    result = df[
        [
            "category",
            "skill",
            "adoption_share_pct",
            "adoption_index",
        ]
    ]

    return result
