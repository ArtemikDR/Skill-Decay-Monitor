# =============================================================================
# Модуль: tests/test_unit_economics.py
# Назначение: Проверка экономики тарифов и порога безубыточности за 30 дней.
# Входные данные: Сценарии и допущения docs/product/PRICING.md.
# Выходные данные: Проверки себестоимости, округления и крайних случаев.
# Зависимости: pytest, scripts.unit_economics.
# Версия: 0.9
# =============================================================================
from dataclasses import replace
from decimal import Decimal

import pytest

from scripts.unit_economics import EXAMPLES, Scenario, calculate


def test_base_case_and_rounding() -> None:
    result = calculate(Scenario(10_000, 300))
    assert result == {
        "revenue": 89_700, "card": Decimal("10.47"), "vat_on_card": Decimal("2.30"),
        "receipt": Decimal("2.99"), "tax_reserve": Decimal("17.94"),
        "refund_reserve": Decimal("5.98"), "margin": Decimal("244.32"),
        "cash_cost": 30_404, "cash_result": 59_296, "full_cost": 50_404,
        "full_result": 39_296, "cost_per_active": Decimal("5.04"),
        "cash_min_buyers": 58, "full_min_buyers": 140,
    }


@pytest.mark.parametrize("case", EXAMPLES.values(), ids=EXAMPLES.keys())
@pytest.mark.parametrize("basis", ["cash", "full"])
def test_break_even_is_minimal(case: Scenario, basis: str) -> None:
    threshold = calculate(case)[basis + "_min_buyers"]
    assert isinstance(threshold, int) and 0 < threshold <= case.active
    assert calculate(replace(case, buyers=threshold))[basis + "_result"] >= 0
    assert calculate(replace(case, buyers=threshold - 1))[basis + "_result"] < 0


def test_empty_audience_and_unreachable_thresholds() -> None:
    empty = calculate(Scenario(0, 0))
    assert empty["cost_per_active"] is None
    assert empty["full_result"] == -24_000
    assert calculate(Scenario(1, 0))["full_min_buyers"] > 1
    cheap = calculate(Scenario(1, 1, price=10))
    assert cheap["receipt"] == Decimal("0.65")
    assert cheap["full_min_buyers"] is None


@pytest.mark.parametrize("case", [Scenario(-1, 0), Scenario(10, -1), Scenario(5, 6),
                                  Scenario(1, 1, price=0), Scenario(1, 1, labor=-1),
                                  Scenario(1, True), Scenario(1, 1, acquisition=-1)])
def test_bad_inputs(case: Scenario) -> None:
    with pytest.raises(ValueError):
        calculate(case)
