# =============================================================================
# Модуль: ML/forecast_v28.py
# Назначение: Прогноз v27 с дополнительной проверкой динамики облачных платформ.
# Входные данные: Таблицы v25 и агрегаты Innovation Graph из v28_platforms.csv.
# Выходные данные: Сверка выпуска v28 и проверка метрик за 2024–2026 годы.
# Зависимости: requirements-ml.txt, forecast_v27.py, forecast_v25.py.
# Версия: 1.0
# =============================================================================
"""Историческая проверка и воспроизведение выпуска с сигналом GitHub для платформ."""

from hashlib import sha256
from io import StringIO

import pandas as pd

if __package__:
    from . import forecast_v27 as previous
else:
    import forecast_v27 as previous


DATA = previous.base.DATA
SOURCE = DATA / "v28_platforms.csv"
OUTPUT = DATA / "forecast_2027_v28.csv"
CHECKSUM = "c4da060b76720c5d39a495278f9363de382ddf7bda41deac579a8e5adef721bd"


def platform_evidence(year: int) -> pd.DataFrame:
    raw = SOURCE.read_text(encoding="utf-8-sig")
    if sha256(raw.encode()).hexdigest() != CHECKSUM:
        raise ValueError("Изменились данные GitHub для платформ")
    data = pd.read_csv(StringIO(raw))
    result = data.loc[data.source_year == year-1, previous.KEYS + ["median", "n"]]
    if (result.empty or result.duplicated(previous.KEYS).any() or not result.category.eq("Platforms").all()
            or not result["median"].isna().eq(result.n.eq(0)).all()):
        raise ValueError(f"{year} — неверные наблюдения платформ")
    return result


def predict(year: int, votes=None) -> pd.DataFrame:
    return previous.predict(year, votes=votes, platform_geography=platform_evidence(year))


if __name__ == "__main__":
    previous.main(predictor=predict, output=OUTPUT)
