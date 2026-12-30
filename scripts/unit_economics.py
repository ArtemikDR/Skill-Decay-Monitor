# =============================================================================
# Модуль: scripts/unit_economics.py
# Назначение: Сценарная оценка экономики SDM за 30 дней, без операций с платежами.
# Входные данные: Активные пользователи, покупатели, рублёвые бюджеты и цена.
# Выходные данные: Суммы в рублях и минимальное число покупателей для покрытия затрат.
# Зависимости: стандартная библиотека Python.
# Версия: 0.9
# =============================================================================
import argparse
from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP


def money(value: Decimal) -> Decimal:
    """Округляем расход на один платёж до копеек."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Scenario:
    active: int
    buyers: int
    price: int = 299
    fixed: int = 4_000
    labor: int = 20_000
    per_active: int = 1
    extra_per_buyer: int = 15
    acquisition: int = 0


def calculate(case: Scenario) -> dict[str, Decimal | int | None]:
    """Одна покупка на плательщика за период. Покупатели входят в активную аудиторию."""
    if any(type(n) is not int or n < 0 for n in asdict(case).values()):
        raise ValueError("Нужны целые неотрицательные значения")
    if case.price == 0 or case.buyers > case.active:
        raise ValueError("Проверьте цену и число покупателей")

    price = Decimal(case.price)
    card = money(price * Decimal("0.035"))
    vat = money(card * Decimal("0.22"))
    receipt = max(Decimal("0.65"), money(price * Decimal("0.01")))
    tax = money(price * Decimal("0.06"))
    refunds = money(price * Decimal("0.02"))
    # Резервы и комиссии относятся ко всем оплаченным заказам, в том числе продлениям.
    deductions = card + vat + receipt + tax + refunds
    margin = price - deductions - case.extra_per_buyer
    base = case.fixed + case.acquisition + case.per_active * case.active
    revenue = case.price * case.buyers
    cash_cost = base + (deductions + case.extra_per_buyer) * case.buyers
    full_cost = cash_cost + case.labor

    def minimum(cost: int) -> int | None:
        if not cost:
            return 0
        if margin <= 0:
            return None
        # Если число больше active, безубыточность в этой аудитории невозможна.
        return int((Decimal(cost) / margin).to_integral_value(rounding=ROUND_CEILING))

    return {
        "revenue": revenue, "card": card, "vat_on_card": vat, "receipt": receipt,
        "tax_reserve": tax, "refund_reserve": refunds, "margin": margin,
        "cash_cost": cash_cost, "cash_result": revenue - cash_cost,
        "full_cost": full_cost, "full_result": revenue - full_cost,
        "cost_per_active": money(full_cost / case.active) if case.active else None,
        "cash_min_buyers": minimum(base), "full_min_buyers": minimum(base + case.labor)
    }


EXAMPLES = {
    "pilot": Scenario(100, 1),
    "small": Scenario(1_000, 30),
    "low": Scenario(10_000, 100),
    "base": Scenario(10_000, 300),
    "growth": Scenario(10_000, 500, fixed=8_000, labor=40_000, per_active=2),
    "stress": Scenario(10_000, 300, fixed=8_000, labor=40_000, per_active=2,
                       extra_per_buyer=30, acquisition=15_000),
    "report": Scenario(10_000, 300, price=149),
    "lower": Scenario(10_000, 300, price=199),
    "upper": Scenario(10_000, 300, price=399),
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Сценарии SDM за 30 дней. Суммы в целых рублях.")
    parser.add_argument("--examples", action="store_true", help="Сценарии из docs/product/PRICING.md")
    for field in asdict(EXAMPLES["base"]):
        parser.add_argument("--" + field.replace("_", "-"), type=int)
    args = vars(parser.parse_args())
    examples = args.pop("examples")
    changes = {key: value for key, value in args.items() if value is not None}
    if examples and changes:
        parser.error("Для примеров используются только исходные параметры")
    scenarios = EXAMPLES if examples else {"custom": Scenario(**(asdict(EXAMPLES["base"]) | changes))}
    try:
        for name, case in scenarios.items():
            report = calculate(case)
            print(name, case)
            print(" ".join(f"{key}={value}" for key, value in report.items()))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
