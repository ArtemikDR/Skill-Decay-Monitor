# =============================================================================
# Модуль: ML/adoption_index.py
# Назначение: Рассчитывает Adoption Index по распространённости технологий внутри их категорий.
# Входные данные: ML/data/forecast_2027.csv с прогнозными долями технологий.
# Выходные данные: Таблица с рассчитанным Adoption Index в каталоге ML/data.
# Зависимости: pandas и стандартная библиотека Python.
# Автор: Мешков Артём | Дата: 2026 | Версия: 0.9
# =============================================================================

from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
SOURCE = DATA / "forecast_2027.csv"


def calculate_adoption(source=SOURCE, output_dir=DATA, base_year=2026):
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

    result.to_csv(
        output_dir / f"adoption_index_{base_year}.csv",
        index=False,
        encoding="utf-8-sig",
    )

    return result


if __name__ == "__main__":
    result = calculate_adoption()

    print(
        f"Adoption рассчитан "
        f"для {len(result)} технологий"
    )

    print(
        "Файл: ML/data/adoption_index_2026.csv"
    )
