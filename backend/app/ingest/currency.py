"""Перевод зарплат в рубли для фильтра «зарплата от» и сортировки.

Курсы — из справочника hh.ru /dictionaries (поле currency[].rate: сколько единиц валюты
в 1 рубле), снимок 2026-10-15. TODO (этап 6): обновлять ежедневно фоновой задачей.
"""

from app.domain.enums import SalaryPeriod

RATES_PER_RUB: dict[str, float] = {
    "RUB": 1.0,
    "AZN": 0.02025,
    "BYR": 0.03587,  # так в справочнике hh
    "BYN": 0.03587,
    "EUR": 0.010647,
    "GEL": 0.030958,
    "KGS": 1.041695,
    "KZT": 5.34188,
    "UAH": 0.535799,
    "USD": 0.011912,
    "UZS": 141.910599,
}


def to_rub_monthly(
    amount: int | None, currency: str | None, period: SalaryPeriod | str | None
) -> int | None:
    """Месячные (или без периода) и годовые суммы; часовую ставку с месячной честно не сравнить."""
    if amount is None or currency is None:
        return None
    if period == SalaryPeriod.YEAR:
        monthly = amount / 12
    elif period in (None, SalaryPeriod.MONTH):
        monthly = float(amount)
    else:
        return None
    rate = RATES_PER_RUB.get(currency)
    if not rate:
        return None
    return round(monthly / rate)
