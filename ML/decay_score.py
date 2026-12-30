# =============================================================================
# Модуль: ML/decay_score.py
# Назначение: Действующая формула индекса для выпуска и сайта.
# Входные данные: Опубликованные компоненты по шкале от 0 до 100.
# Выходные данные: Балл устаревания с округлением до сотых.
# Зависимости: Стандартная библиотека Python.
# Версия: 1.0
# =============================================================================
from decimal import Decimal, ROUND_HALF_EVEN

WEIGHTS = (1, 99, 0)
FIELDS = ("adoption_index", "momentum_index", "loyalty_index")


def score(row: dict) -> str:
    value = sum(weight * (100 - Decimal(str(row[field])))
                for weight, field in zip(WEIGHTS, FIELDS) if weight) / 100
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))
