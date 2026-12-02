"""Unit tests for the pure payroll and leave rules (no database)."""

from datetime import date
from decimal import Decimal

import pytest

from borderless.rules import business_days, compute_payslip, contract_active_in, month_bounds


def test_payslip_monthly_gross_and_taxes():
    line = compute_payslip(Decimal("120000"), employer_rate=Decimal("0.17"), income_rate=Decimal("0.10"))
    assert line.gross == Decimal("10000.00")
    assert line.employer_tax == Decimal("1700.00")
    assert line.income_tax == Decimal("1000.00")
    assert line.net == Decimal("9000.00")


def test_payslip_rounds_half_up_to_cents():
    # 100000 / 12 = 8333.333...; 8333.33 * 0.1150 = 958.33295 -> 958.33
    line = compute_payslip(Decimal("100000"), employer_rate=Decimal("0.1150"), income_rate=Decimal("0.25"))
    assert line.gross == Decimal("8333.33")
    assert line.employer_tax == Decimal("958.33")
    assert line.income_tax == Decimal("2083.33")
    assert line.net == line.gross - line.income_tax


def test_payslip_employer_cost_is_gross_plus_employer_tax():
    line = compute_payslip(Decimal("60000"), employer_rate=Decimal("0.2"), income_rate=Decimal("0.3"))
    assert line.employer_cost == Decimal("6000.00")


def test_business_days_skips_weekends():
    # Fri 2026-12-04 .. Mon 2026-12-07 = Fri + Mon
    assert business_days(date(2026, 12, 4), date(2026, 12, 7)) == 2
    assert business_days(date(2026, 12, 7), date(2026, 12, 11)) == 5
    assert business_days(date(2026, 12, 5), date(2026, 12, 6)) == 0


def test_business_days_rejects_reversed_range():
    with pytest.raises(ValueError):
        business_days(date(2026, 12, 7), date(2026, 12, 4))


def test_month_bounds_handles_december_and_leap_february():
    assert month_bounds(date(2026, 12, 1)) == (date(2026, 12, 1), date(2026, 12, 31))
    assert month_bounds(date(2028, 2, 1)) == (date(2028, 2, 1), date(2028, 2, 29))


@pytest.mark.parametrize(
    ("start", "end", "active"),
    [
        (date(2026, 1, 1), None, True),
        (date(2026, 11, 30), None, True),  # starts in the period
        (date(2026, 12, 1), None, False),  # starts after
        (date(2025, 1, 1), date(2026, 11, 1), True),  # ends in the period
        (date(2025, 1, 1), date(2026, 10, 31), False),  # ended before
    ],
)
def test_contract_active_in_period(start, end, active):
    assert contract_active_in(start, end, date(2026, 11, 1)) is active
