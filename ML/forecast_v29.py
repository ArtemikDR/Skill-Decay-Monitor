# =============================================================================
# Модуль: ML/forecast_v29.py
# Назначение: Перепроверка слабых сигналов роста по планам разработчиков.
# Входные данные: Прогноз v28, текущая и предыдущая доступные волны опроса.
# Выходные данные: Направления v29 и неизменённые числовые показатели v28.
# Зависимости: requirements-ml.txt, forecast_v25.py, forecast_v27.py, forecast_v28.py.
# Версия: 1.0
# =============================================================================
"""Контроль ложных сигналов роста. Числовой прогноз и индексы сохраняются."""

import numpy as np
import pandas as pd

if __package__:
    from . import forecast_v25 as base, forecast_v27 as evaluation, forecast_v28 as previous
else:
    import forecast_v25 as base
    import forecast_v27 as evaluation
    import forecast_v28 as previous


OUTPUT = previous.DATA / "forecast_2027_v29.csv"


def confirm_growth(year: int, issued: pd.DataFrame, waves: pd.DataFrame) -> pd.DataFrame:
    """Учитываем только смежные вопросы о планах в той же категории."""
    if issued.empty or not issued.source_year.eq(year-1).all():
        raise ValueError("Год выдачи не совпадает с запросом")
    features = base.KEYS + ["wanted", "log_mentions", "log_answered"]
    current = waves.loc[waves.source_year == year-1, features].copy()
    earlier = waves.loc[waves.source_year == year-2, base.PAIR + ["wanted"]]
    current = current.merge(earlier.rename(columns={"wanted": "before"}), how="left",
                            on=base.PAIR, validate="1:1")
    rows = issued[base.KEYS + ["relative", "predicted_growth", "status"]].merge(
        current, on=base.KEYS, how="left", validate="1:1", indicator=True, sort=False)
    if not rows._merge.eq("both").all():
        raise ValueError("Не все технологии найдены в исходном опросе")
    # Масштаб шума разности двух логарифмов доли при сравнимом объёме опросов.
    mentions = np.expm1(rows.log_mentions)
    answers = np.expm1(rows.log_answered)
    if not (np.isfinite(mentions) & np.isfinite(answers) & (answers >= mentions) & (mentions > 0)).all():
        raise ValueError("Нарушена согласованность числа упоминаний и ответов")
    noise = np.sqrt(2 * (1/mentions - 1/answers))
    # При отсутствии любой доли намерений сохраняем исходное направление.
    plans = rows.wanted.notna() & rows.before.notna() & rows.wanted.le(rows.before)
    weak = rows.relative.lt(noise) & rows.predicted_growth.between(-.1, .1)
    reassess = rows.status.eq("RISING") & plans & weak
    result = issued.copy()
    result.loc[reassess.to_numpy(), "status"] = "STABLE"
    return result


def predict(year: int, votes=None) -> pd.DataFrame:
    issued = previous.predict(year, votes=votes)
    waves = pd.read_csv(base.SOURCE / "survey.csv")
    return confirm_growth(year, issued, waves)


if __name__ == "__main__":
    evaluation.main(predictor=predict, output=OUTPUT)
