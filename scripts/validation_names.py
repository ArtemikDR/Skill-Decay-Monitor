# =============================================================================
# Модуль: scripts/validation_names.py
# Назначение: Проверка прогнозов v30 с учётом переименований в смежных опросах.
# Входные данные: Выпущенные прогнозы, ежегодные агрегаты ML/data/v25.
# Выходные данные: Две сопоставимые оценки, исходная и с уточнёнными названиями.
# Зависимости: requirements-ml.txt, ML.forecast_v25, ML.forecast_v27, ML.forecast_v30.
# Версия: 1.0
# =============================================================================
"""Сопоставление после выдачи прогноза. Обучение и официальный архив не меняются."""

import pandas as pd

from ML import forecast_v25 as base, forecast_v27 as evaluation, forecast_v30 as active


# Ключ включает год ответа и категорию. Пары с расширением вопроса не объединяем.
RENAMED = {
    (2025, "Languages", "Cobol"): "COBOL",
    (2025, "Web", "ASP.NET CORE"): "ASP.NET Core",
    (2026, "Platforms", "Digital Ocean"): "DigitalOcean",
    (2026, "Platforms", "Maven (build tool)"): "Maven",
    (2026, "Platforms", "Pip"): "pip",
}


def reconcile(year: int, issued: pd.DataFrame, waves: pd.DataFrame) -> pd.DataFrame:
    """Сохраняем исходную подпись прогноза. Одному прогнозу отвечает одна строка."""
    future = waves.loc[waves.source_year.eq(year), base.KEYS + ["adoption"]].copy()
    if issued.duplicated(base.PAIR).any() or future.duplicated(base.PAIR).any():
        raise ValueError("Повтор записи в опросе или прогнозе")
    for (target, category, old), new in RENAMED.items():
        if target != year:
            continue
        forecasts = issued.loc[issued.category.eq(category), "skill"]
        rows = future.category.eq(category)
        matches = rows & future.skill.eq(new)
        if not forecasts.eq(old).any() or not matches.any():
            continue
        if forecasts.eq(new).any() or (rows & future.skill.eq(old)).any():
            raise ValueError(f"{year} — неоднозначное соответствие {old} и {new}")
        future.loc[matches, "skill"] = old
    return base.observed(year, issued, future)


def main() -> None:
    waves = pd.read_csv(base.SOURCE / "survey.csv")
    literal, aligned = [], []
    for year, sizes in {2024: (140, 134, 134), 2025: (146, 101, 103), 2026: (141, 132, 135)}.items():
        issued = evaluation.site_population(active.predict(year))
        issued["predicted_growth"] = (100 * issued.predicted_growth).round(2) / 100
        before = base.observed(year, issued, waves)
        after = reconcile(year, issued, waves)
        if (len(issued), len(before), len(after)) != sizes:
            raise ValueError(f"{year} — изменился состав проверки")
        common = after.set_index(base.PAIR).loc[before.set_index(base.PAIR).index]
        pd.testing.assert_frame_equal(before.set_index(base.PAIR), common)
        literal.append(before)
        aligned.append(after)
        evaluation.report(f"{year} literal", before)
        evaluation.report(f"{year} aligned", after)
        added = after.loc[~after.set_index(base.PAIR).index.isin(common.index)]
        for row in added.itertuples():
            print(year, row.category, row.skill, "->", RENAMED[year, row.category, row.skill],
                  row.status, row.observed, f"{100 * (row.adoption_next / row.adoption - 1):+.2f}%")
    evaluation.report("2024–2026 literal", pd.concat(literal))
    evaluation.report("2024–2026 aligned", pd.concat(aligned))


if __name__ == "__main__":
    main()
