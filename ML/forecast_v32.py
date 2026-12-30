# =============================================================================
# Модуль: ML/forecast_v32.py
# Назначение: Сверка слабых направлений с историей категории с весами 1/99/0.
# Входные данные: Волны и модели v31. Данные результатов присоединяются после выдачи.
# Выходные данные: Выпуск 2027, ретроспектива 2026 и парные сравнения 2024–2026.
# Зависимости: requirements-ml.txt, ML.forecast_v31.
# Версия: 1.0
# =============================================================================
"""Контроль ложных тревог при слабом числовом изменении, без обучения при поиске."""

import argparse
import csv
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from .decay_score import score
    from . import forecast_v31 as previous
else:
    from decay_score import score
    import forecast_v31 as previous

base, extension, evaluation = previous.base, previous.extension, previous.evaluation
OUTPUT = base.DATA / "forecast_2027_v32.csv"
CHECK = base.DATA / "validation_2026_v32.csv"


def confirm_history(year: int, rows: pd.DataFrame, waves: pd.DataFrame) -> pd.DataFrame:
    """Сверяем слабый сигнал с историей строго до прогнозируемого года."""
    current = waves.loc[waves.source_year < year, base.KEYS + ["adoption"]].copy()
    if (current.source_year.max() != year-1 or not rows.source_year.eq(year-1).all()
            or not current.adoption.between(0, 1, inclusive="right").all()):
        raise ValueError("Нарушена дата или доля использования")
    earlier = current.copy()
    earlier.source_year += 1
    data = current.merge(earlier, on=base.KEYS, suffixes=("", "_prior"), validate="1:1")
    growth = np.log(data.adoption / data.adoption_prior)
    data["shift"] = growth - growth.groupby([data.source_year, data.category]).transform("median")
    mean = data.groupby(base.PAIR)["shift"].mean()
    target = pd.MultiIndex.from_frame(rows[base.PAIR])
    sign = rows.status.map({"DECLINING": -1, "STABLE": 0, "RISING": 1}).to_numpy()
    opposite = (mean.reindex(target).to_numpy() * sign < 0)
    for lag in (1, 2):
        history = data.loc[data.source_year.eq(year-lag)].set_index(base.PAIR)["shift"]
        opposite &= (history.reindex(target).to_numpy() * sign < 0)
    result = rows.copy()
    result.loc[opposite & rows.predicted_growth.abs().le(.10).to_numpy(), "status"] = "STABLE"
    return result


def decline_alerts(year: int, rows: pd.DataFrame, counts: pd.DataFrame, views: dict) -> pd.Series:
    """Отдельный порог предупреждения. Прогнозы без подтверждения сохраняют свой класс."""
    if (rows.empty or not rows.source_year.eq(year-1).all() or not rows.target_year.eq(year).all()
            or rows.duplicated(base.PAIR).any()):
        raise ValueError("Неверные строки проверки спада")
    sample = counts.loc[counts.source_year.isin([year-2, year-1])].copy()
    if (sample.duplicated(base.KEYS).any() or not sample.answered.gt(0).all()
            or not sample.loyal.between(0, sample.answered).all()
            or not np.isfinite(sample[["loyal", "answered"]]).all().all()):
        raise ValueError("Неполные данные о постоянной аудитории")
    sample["rate"] = sample.loyal / sample.answered
    sample["variance"] = sample.rate * (1-sample.rate) / sample.answered
    cols = base.PAIR + ["rate", "variance"]
    now = sample.loc[sample.source_year.eq(year-1), cols]
    past = sample.loc[sample.source_year.eq(year-2), cols]
    aligned = rows[base.PAIR].merge(now, how="left", on=base.PAIR, sort=False, validate="1:1")
    aligned = aligned.merge(past, how="left", on=base.PAIR, suffixes=("", "_old"), sort=False, validate="1:1")
    noise = np.sqrt(aligned.variance + aligned.variance_old)
    shrink = (aligned.rate_old - aligned.rate > 1.96 * noise).to_numpy()
    # Нельзя заменять пропуски нулями или обращаться к исходам прогнозируемого года.
    outside = np.array([base.view_features(views, skill, year-1)[0] < 0 for skill in rows.skill])
    github = rows.n.gt(0) & rows["median"].lt(0) & np.isfinite(rows["median"])
    strong = (rows.status.eq("DECLINING") & rows.predicted_growth.lt(-.10)
              & rows.relative.lt(np.log(.90)) & np.isfinite(rows.relative)
              & np.isfinite(rows.predicted_growth))
    return (strong & shrink & (github | outside)).fillna(False)


def assess(year: int, data: pd.DataFrame) -> pd.DataFrame:
    """Строгий сигнал рассчитывается до присоединения фактического результата."""
    counts = pd.read_csv(previous.previous.COUNTS)
    _, _, views = base.observations(year)
    result = data.copy()
    result["decline_alert"] = decline_alerts(year, result, counts, views)
    return result


def release(rows: pd.DataFrame, waves: pd.DataFrame, original: str) -> str:
    """Сохраняем компоненты и численные прогнозы v31, пересчитываем итоговый балл."""
    data = assess(2027, confirm_history(2027, evaluation.site_population(rows), waves))
    directions = data.set_index(base.PAIR).status.to_dict()
    alerts = data.set_index(base.PAIR).decline_alert.to_dict()
    source = csv.DictReader(StringIO(original), strict=True)
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=source.fieldnames + ["decline_alert"], lineterminator="\n")
    writer.writeheader()
    count = 0
    for row in source:
        key = (row["category"], row["skill"])
        row["status"] = directions.pop(key, row["status"])
        row["decline_alert"] = int(alerts.get(key, False))
        row["decay_index"] = score(row)
        writer.writerow(row)
        count += 1
    if count != 303 or directions or len(data) != 167:
        raise ValueError("Не все категории выпуска совпали с базовой моделью")
    return stream.getvalue()


def audit(year: int, rows: pd.DataFrame, tools: pd.DataFrame, extra: pd.DataFrame,
          waves: pd.DataFrame) -> pd.DataFrame:
    candidate = assess(year, confirm_history(year, rows, waves))
    updated = previous.compare(year, candidate, tools, extra)
    reference = previous.compare(year, rows, tools, extra)
    if not updated[base.PAIR + ["observed", "predicted_growth"]].equals(
            reference[base.PAIR + ["observed", "predicted_growth"]]):
        raise ValueError("Разные выборки или изменена численная оценка")
    updated = updated.copy()
    updated["decline_alert"] = updated.decline_alert.eq(True)
    updated["v31"] = reference.status
    return updated


def report(label: str, data: pd.DataFrame) -> None:
    actual, signal = data.observed.eq("DECLINING"), data.decline_alert
    print(label, "строгие предупреждения", int(signal.sum()), "верно", int((signal & actual).sum()),
          "ложно", int((signal & ~actual).sum()), "пропущено", int((~signal & actual).sum()), flush=True)
    old = data.v31.eq(data.observed)
    new = data.status.eq(data.observed)
    evaluation.report(label+" v31", data.assign(status=data.v31))
    evaluation.report(label+" v32", data)
    print("Исправлено", int((~old & new).sum()), "потеряно", int((old & ~new).sum()), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Проверить все годы и пересчитать v31")
    parser.add_argument("--export-dir", type=Path, help="Сохранить в новые файлы")
    args = parser.parse_args()
    waves = pd.read_csv(base.SOURCE / "survey.csv")
    extra = pd.read_csv(extension.SOURCE)
    years = []
    for year in ((2024,2025,2026) if args.check else (2026,)):
        data = audit(year, previous.previous.predict(year), extension.predict(year, extra), extra, waves)
        report(str(year), data)
        years.append(data)
    if args.check:
        report("2024–2026", pd.concat(years))
    previous.verify(CHECK, previous.retrospective(years[-1]), args.export_dir)
    rows = previous.previous.predict(2027)
    original = previous.OUTPUT.read_text(encoding="utf-8-sig")
    if args.check:
        rebuilt = previous.release(rows, extension.predict(2027, extra),
                                   extension.predict(2027, pd.read_csv(previous.PROVIDERS)), extra)
        if rebuilt != original:
            raise ValueError("Не совпал исходный выпуск v31")
    previous.verify(OUTPUT, release(rows, waves, original), args.export_dir)


if __name__ == "__main__":
    main()
