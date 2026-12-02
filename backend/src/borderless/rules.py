"""Pure payroll and leave rules. Rates are illustrative flat rates, not tax law."""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def _money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PayslipLine:
    gross: Decimal
    employer_tax: Decimal
    income_tax: Decimal
    net: Decimal

    @property
    def employer_cost(self) -> Decimal:
        return self.gross + self.employer_tax


def compute_payslip(annual_salary: Decimal, *, employer_rate: Decimal, income_rate: Decimal) -> PayslipLine:
    # ponytail: no proration for mid-month starts and one flat income-tax rate per country.
    gross = _money(annual_salary / 12)
    employer_tax = _money(gross * employer_rate)
    income_tax = _money(gross * income_rate)
    return PayslipLine(gross, employer_tax, income_tax, gross - income_tax)


def business_days(start: date, end: date) -> int:
    if end < start:
        raise ValueError("end before start")
    days = (end - start).days + 1
    return sum(1 for i in range(days) if (start + timedelta(i)).weekday() < 5)


def month_bounds(period: date) -> tuple[date, date]:
    return period.replace(day=1), period.replace(day=calendar.monthrange(period.year, period.month)[1])


def contract_active_in(start: date, end: date | None, period: date) -> bool:
    first, last = month_bounds(period)
    return start <= last and (end is None or end >= first)
