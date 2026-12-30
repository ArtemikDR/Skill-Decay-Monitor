# =============================================================================
# Модуль: ML/forecast_v30.py
# Назначение: Сверка сигнала с лояльной аудиторией и расширение годового прогноза.
# Входные данные: Выпуск v29, агрегаты опросов и пять дополнительных категорий.
# Выходные данные: Проверка направлений, величины изменений, индексы на 2027 год.
# Зависимости: requirements-ml.txt, forecast_v29.py, forecast_extension.py.
# Версия: 1.0
# =============================================================================
"""Контроль исходного набора и переноса на новые категории ведётся отдельно."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from . import forecast_v29 as previous, forecast_extension as extension
else:
    import forecast_v29 as previous
    import forecast_extension as extension


base = previous.base
evaluation = previous.evaluation
COUNTS = base.DATA / "v30_retained.csv"
OUTPUT = base.DATA / "forecast_2027_v30.csv"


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


def audit(extra: pd.DataFrame) -> None:
    waves = pd.read_csv(base.SOURCE / "survey.csv")
    primary = []
    for year, sizes in {2024: (140, 134), 2025: (146, 101), 2026: (141, 132)}.items():
        issued = evaluation.site_population(predict(year))
        actual = base.observed(year, issued, waves)
        if (len(issued), len(actual)) != sizes:
            raise ValueError(f"{year} — изменился состав основной проверки")
        actual["predicted_growth"] = (100 * actual.predicted_growth).round(2) / 100
        evaluation.report(f"{year} primary {sizes[1]}/{sizes[0]}", actual)
        primary.append(actual)
    evaluation.report("2024–2026 primary", pd.concat(primary))
    tools = extension.audit(extra)
    for existing, added in zip(primary, tools):
        evaluation.report(f"{existing.target_year.iloc[0]} combined", pd.concat([existing, added]))
    evaluation.report("2024–2026 combined", pd.concat(primary + tools))


def release(extra: pd.DataFrame) -> str:
    original = evaluation.release(predict(2027))
    if original != previous.OUTPUT.read_text(encoding="utf-8-sig"):
        raise ValueError("Изменились исходные 167 прогнозов")
    extended = extension.release(extension.predict(2027, extra))
    names = pd.read_csv(previous.OUTPUT).skill.str.casefold()
    if extended.skill.str.casefold().isin(names).any():
        raise ValueError("Повтор технологий в разных категориях")
    return original + extended.to_csv(index=False, header=False, lineterminator="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Повторить проверку по годам")
    parser.add_argument("--export", type=Path, help="Сохранить выпуск в новый файл")
    args = parser.parse_args()
    extra = pd.read_csv(extension.SOURCE)
    if args.check:
        audit(extra)
    body = release(extra)
    print("2027", sha256(body.encode()).hexdigest(), flush=True)
    if args.export:
        with args.export.open("x", encoding="utf-8", newline="") as stream:
            stream.write(body)
    elif OUTPUT.read_text(encoding="utf-8-sig") != body:
        raise ValueError("Выпуск отличается от пересчёта")
    else:
        print("Индексы и статусы совпали с пересчётом.")


if __name__ == "__main__":
    main()
