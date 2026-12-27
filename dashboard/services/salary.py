"""Сравним только зарплаты с одинаковой валютой, периодом и налоговым статусом."""
from collections import defaultdict
from statistics import median
from dashboard.services.profession import number


def summary(items):
    groups = defaultdict(list)
    missing = 0
    for vacancy in items:
        salary = vacancy.get("salary_range") or vacancy.get("salary")
        if not isinstance(salary, dict) or not salary.get("currency"):
            missing += 1
            continue
        low, high = number(salary.get("from")), number(salary.get("to"))
        low = low if low is not None and low > 0 else None
        high = high if high is not None and high > 0 else None
        if low is None and high is None or low is not None and high is not None and low > high:
            missing += 1
            continue
        # Никаких предположений о месяцах, валюте или налогах.
        mode = salary.get("mode") or {}
        period = mode.get("id") if isinstance(mode, dict) else None
        gross = salary.get("gross")
        tax = "gross" if gross is True else "net" if gross is False else "unknown"
        groups[(salary["currency"], period or "unknown", tax)].append((low, high))
    output = []
    for (currency, period, tax), bounds in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        # Медиана середины только двухсторонних вилок.
        mid = [(low + high) / 2 for low, high in bounds if low is not None and high is not None]
        output.append(dict(currency=currency, period=period, tax=tax, count=len(bounds),
                           complete=len(mid), one_sided=len(bounds)-len(mid),
                           median=median(mid) if len(mid) >= 3 else None))
    return {"groups": output, "without_salary": missing, "total": len(items)}
