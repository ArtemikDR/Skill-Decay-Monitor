# =============================================================================
# Модуль: dashboard/services/forecast.py
# Назначение: Проверка единственного выпуска v32+ и исторических результатов.
# Входные данные: Таблица статусов на 2027 год и ключи технологий с индексами.
# Выходные данные: Статусы по категории и технологии или ошибка целостности среза.
# Зависимости: Стандартная библиотека Python.
# Версия: 1.0
# =============================================================================
import csv
from hashlib import sha256
from io import StringIO
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "ML/data"
CURRENT = DATA / "forecast_2027_v32_plus.csv"
CURRENT_VERSION = "v32+"
EXTENSION = frozenset({"IDE", "CodeTest", "KnowMgmt", "EntSearch", "SecOps", "LLM"})
CATALOG_SIZE = 303
CURRENT_SHA = "2f355fccd31c7dc466d37eaa63db4556ba4143641f9eb5361b0bd18c920872b6"
LABELS = ("DECLINING", "STABLE", "RISING")


@lru_cache(maxsize=2)
def _load_current(path: Path, modified: int, size: int) -> tuple[dict, ...]:
    body = path.read_text(encoding="utf-8-sig")
    if sha256(body.encode()).hexdigest() != CURRENT_SHA:
        raise ValueError("Повреждён выпуск v32+")
    rows = tuple(csv.DictReader(StringIO(body), strict=True))
    if (len(rows) != CATALOG_SIZE or len({row["skill"].casefold() for row in rows}) != len(rows)
            or any(row["status"] not in LABELS or row["predicted_status"] not in LABELS for row in rows)
            or any(row["decline_alert"] not in {"0","1"} or
                   (row["decline_alert"] == "1" and (row["status"] != "DECLINING"
                    or row["predicted_status"] != "DECLINING" or row["category"] in EXTENSION))
                   for row in rows)):
        raise ValueError("Неполный выпуск v32+")
    return rows


def current() -> tuple[dict, ...]:
    stat = CURRENT.stat()
    return _load_current(CURRENT, stat.st_mtime_ns, stat.st_size)

HISTORY = DATA / "validation_2026_v32_plus.csv"
HISTORY_SHA = "a728027156858f78602915d64dd524524e7f6dc54cfbc9f6aa70102b9061b0d7"


@lru_cache(maxsize=2)
def _load_history(path: Path, modified: int, size: int) -> dict:
    """Ретроспектива сверяется отдельно. Она не участвует в расчёте индексов."""
    body = path.read_text(encoding="utf-8-sig")
    if sha256(body.encode()).hexdigest() != HISTORY_SHA:
        raise ValueError("Повреждена ретроспектива v32+")
    result = {}
    for row in csv.DictReader(StringIO(body), strict=True):
        pair = row["category"], row["skill"]
        if pair in result or row["status"] not in LABELS or row["observed"] not in LABELS:
            raise ValueError("Ошибочная строка проверки за 2026 год")
        result[pair] = dict(predicted=row["status"], observed=row["observed"], growth=float(row["growth_pct"]))
    if len(result) != 153:
        raise ValueError("Неполная проверка за 2026 год")
    return result


def history() -> dict:
    stat = HISTORY.stat()
    return _load_history(HISTORY, stat.st_mtime_ns, stat.st_size)
