# =============================================================================
# Модуль: dashboard/services/forecast.py
# Назначение: Проверка выпуска v32 и загрузка резервного прогноза v25.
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

FILE = Path(__file__).resolve().parents[2] / "ML/data/status_2027_v25.csv"
VERSION = "v25 median1"
CURRENT = FILE.with_name("forecast_2027_v32.csv")
CURRENT_VERSION = "v32"
NUMERIC_VERSION = "v31"
EXTENSION = frozenset({"IDE", "CodeTest", "KnowMgmt", "EntSearch", "SecOps", "LLM"})
CATALOG_SIZE = 303
CURRENT_SHA = "22b9f8674d82827f9c1bfe086d001b3bf9443e1e82a2052acb9f6eb67e09ade9"
LABELS = ("DECLINING", "STABLE", "RISING")
# Контроль именно проверенного выпуска, в том числе подмены одного допустимого класса другим.
RELEASE = "f4cd2459a61fdf35d4a8d02e2398bb83c1f301b69cab960a5e4ea9fabe3ffc35"


@lru_cache(maxsize=2)
def _load(path: Path, modified: int, size: int) -> dict[tuple[str, str], str]:
    # Время и длина входят в ключ кэша. Новая таблица устанавливается через os.replace.
    result = {}
    data = path.read_text(encoding="utf-8-sig")
    if sha256(data.encode()).hexdigest() != RELEASE:
        raise ValueError("Прогноз не совпадает с проверенным выпуском v25")
    with StringIO(data) as stream:
        for row in csv.DictReader(stream, strict=True):
            pair = (row["category"], row["skill"])
            votes = [int(row[name]) for name in LABELS]
            if (not all(pair) or pair in result or (row["source_year"], row["target_year"]) != ("2026", "2027")
                    or min(votes) < 0 or sum(votes) != 72 or int(row["n"]) < 0
                    or row["forecast"] not in LABELS or row["status"] not in LABELS):
                raise ValueError("Повреждён прогноз v25")
            result[pair] = row["status"]
    return result


def directions(catalog: dict) -> dict[tuple[str, str], str]:
    stat = FILE.stat()
    result = _load(FILE, stat.st_mtime_ns, stat.st_size)
    if not result or set(result) != {(r["category"], r["skill"]) for r in catalog.values()}:
        raise ValueError("Наборы технологий в прогнозе и в индексе не совпадают")
    return result

@lru_cache(maxsize=2)
def _load_current(path: Path, modified: int, size: int) -> tuple[dict, ...]:
    body = path.read_text(encoding="utf-8-sig")
    if sha256(body.encode()).hexdigest() != CURRENT_SHA:
        raise ValueError("Повреждён выпуск v32")
    rows = tuple(csv.DictReader(StringIO(body), strict=True))
    if (len(rows) != CATALOG_SIZE or len({row["skill"].casefold() for row in rows}) != len(rows)
            or any(row["status"] not in LABELS or row["predicted_status"] not in LABELS for row in rows)
            or any(row["decline_alert"] not in {"0","1"} or
                   (row["decline_alert"] == "1" and (row["status"] != "DECLINING"
                    or row["predicted_status"] != "DECLINING" or row["category"] in EXTENSION))
                   for row in rows)):
        raise ValueError("Неполный выпуск v32")
    return rows


def current() -> tuple[dict, ...]:
    stat = CURRENT.stat()
    return _load_current(CURRENT, stat.st_mtime_ns, stat.st_size)

HISTORY = FILE.with_name("validation_2026_v32.csv")
HISTORY_SHA = "23570d7fbfb5bd36394ba6397675300eb9d4fbfcd4e83801b66a24e8972fcb05"


@lru_cache(maxsize=2)
def _load_history(path: Path, modified: int, size: int) -> dict:
    """Ретроспектива сверяется отдельно. Она не участвует в расчёте индексов."""
    body = path.read_text(encoding="utf-8-sig")
    if sha256(body.encode()).hexdigest() != HISTORY_SHA:
        raise ValueError("Повреждена ретроспектива v32")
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
