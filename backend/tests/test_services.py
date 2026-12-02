"""Business rules against a real Postgres: hiring, leave validation and approval, payroll runs."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from borderless import models as m
from borderless import services
from borderless.auth import Viewer
from borderless.models import LeaveStatus, LeaveType, Role

TODAY = date(2026, 12, 2)  # a Wednesday


async def admin_of(s, company_id=1):
    return Viewer(1, Role.ADMIN, company_id, None)


async def first_employee_viewer(s, company_id=1):
    user = await s.scalar(select(m.User).where(m.User.company_id == company_id, m.User.employee_id.is_not(None)))
    return Viewer(user.id, Role.EMPLOYEE, company_id, user.employee_id)


def hire(**kw):
    base = dict(full_name="Test Person", email="t.person@acme.example", job_title="Engineer", country_code="SG",
                annual_salary=Decimal("96000"), start_date=date(2026, 12, 1))  # fmt: skip
    return services.HireInput(**(base | kw))


async def test_hire_creates_employee_and_contract_in_country_currency(session):
    async with session() as s, s.begin():
        emp = await services.hire_employee(s, await admin_of(s), hire(country_code="JP"))
        contract = await s.scalar(select(m.Contract).where(m.Contract.employee_id == emp.id))
    assert emp.company_id == 1 and contract.currency == "JPY" and contract.end_date is None


async def test_hire_rejects_duplicate_email_unknown_country_and_non_admin(session):
    async with session() as s, s.begin():
        await services.hire_employee(s, await admin_of(s), hire())
        with pytest.raises(services.DomainError) as e:
            await services.hire_employee(s, await admin_of(s), hire(full_name="Someone Else"))
        assert e.value.field == "email"
        with pytest.raises(services.DomainError) as e:
            await services.hire_employee(s, await admin_of(s), hire(email="x@y.example", country_code="ZZ"))
        assert e.value.field == "countryCode"
        with pytest.raises(services.NotAllowed):
            await services.hire_employee(s, await first_employee_viewer(s), hire(email="z@y.example"))


def test_hire_input_validation():
    with pytest.raises(ValueError):
        hire(email="not-an-email")
    with pytest.raises(ValueError):
        hire(annual_salary=Decimal("-1"))
    with pytest.raises(ValueError):
        hire(country_code="sg")
    assert hire(email="  MiXed@Case.Example ").email == "mixed@case.example"


def leave(start: date, end: date, kind=LeaveType.ANNUAL):
    return services.LeaveInput(leave_type=kind, start_date=start, end_date=end)


async def _clear_leave(s, employee_id):
    for r in await s.scalars(select(m.LeaveRequest).where(m.LeaveRequest.employee_id == employee_id)):
        await s.delete(r)
    await s.flush()


async def test_submit_leave_counts_business_days_and_starts_pending(session):
    async with session() as s, s.begin():
        v = await first_employee_viewer(s)
        await _clear_leave(s, v.employee_id)
        req = await services.submit_leave(s, v, leave(date(2027, 1, 4), date(2027, 1, 10)), today=TODAY)
    assert req.days == 5 and req.status is LeaveStatus.PENDING


@pytest.mark.parametrize(
    ("start", "end", "field"),
    [
        (date(2026, 12, 1), date(2026, 12, 3), "startDate"),  # in the past
        (date(2027, 1, 9), date(2027, 1, 10), "endDate"),  # weekend only
        (date(2027, 1, 4), date(2027, 3, 1), "endDate"),  # > 30 working days
    ],
)
async def test_submit_leave_rejects_invalid_ranges(session, start, end, field):
    async with session() as s, s.begin():
        v = await first_employee_viewer(s)
        with pytest.raises(services.DomainError) as e:
            await services.submit_leave(s, v, leave(start, end), today=TODAY)
    assert e.value.field == field


async def test_submit_leave_rejects_overlap_and_allowance_overrun(session):
    async with session() as s, s.begin():
        v = await first_employee_viewer(s)
        await _clear_leave(s, v.employee_id)
        await services.submit_leave(s, v, leave(date(2027, 2, 1), date(2027, 2, 5)), today=TODAY)
        with pytest.raises(services.DomainError, match="overlaps"):
            await services.submit_leave(s, v, leave(date(2027, 2, 5), date(2027, 2, 8)), today=TODAY)
        country = await s.scalar(
            select(m.Country)
            .join(m.Employee, m.Employee.country_code == m.Country.code)
            .where(m.Employee.id == v.employee_id)
        )
        # Fill the rest of the year's allowance week by week, then one more week must fail.
        left, start = country.annual_leave_days - 5, date(2027, 3, 1)
        while left >= 5:
            await services.submit_leave(s, v, leave(start, start + timedelta(days=4)), today=TODAY)
            left, start = left - 5, start + timedelta(days=7)
        with pytest.raises(services.DomainError, match="allowance"):
            await services.submit_leave(s, v, leave(start, start + timedelta(days=4)), today=TODAY)
        # Unpaid leave does not draw on the allowance.
        await services.submit_leave(s, v, leave(start, start + timedelta(days=4), LeaveType.UNPAID), today=TODAY)


async def test_decide_leave_once_and_only_within_company(session):
    async with session() as s, s.begin():
        v = await first_employee_viewer(s)
        await _clear_leave(s, v.employee_id)
        req = await services.submit_leave(s, v, leave(date(2027, 1, 4), date(2027, 1, 5)), today=TODAY)
        with pytest.raises(services.DomainError, match="not found"):
            await services.decide_leave(s, Viewer(99, Role.ADMIN, 2, None), req.id, True)
        with pytest.raises(services.NotAllowed):
            await services.decide_leave(s, v, req.id, True)
        done = await services.decide_leave(s, await admin_of(s), req.id, True)
        assert done.status is LeaveStatus.APPROVED and done.decided_by_user_id == 1
        with pytest.raises(services.DomainError, match="already approved"):
            await services.decide_leave(s, await admin_of(s), req.id, False)


async def test_run_payroll_one_payslip_per_active_employee_and_no_duplicates(session):
    period = date(2026, 11, 1)
    async with session() as s, s.begin():
        admin = await admin_of(s)
        code = await s.scalar(select(m.Employee.country_code).where(m.Employee.company_id == 1).limit(1))
        run = await services.run_payroll(s, admin, code, date(2026, 11, 17))  # normalised to the 1st
        assert run.period == period
        n = await s.scalar(select(func.count()).where(m.Payslip.payroll_run_id == run.id))
        expected = await s.scalar(
            select(func.count(func.distinct(m.Contract.employee_id)))
            .join(m.Employee, m.Employee.id == m.Contract.employee_id)
            .where(m.Employee.company_id == 1, m.Contract.country_code == code, m.Contract.end_date.is_(None))
        )
        assert n == expected > 0
        with pytest.raises(services.DomainError, match="already been run"):
            await services.run_payroll(s, admin, code, period)


async def test_run_payroll_uses_the_contract_active_in_the_period(session):
    async with session() as s, s.begin():
        admin = await admin_of(s)
        emp = await services.hire_employee(
            s, admin, hire(country_code="DE", annual_salary=Decimal("60000"), start_date=date(2026, 1, 1))
        )
        old = await s.scalar(select(m.Contract).where(m.Contract.employee_id == emp.id))
        old.end_date = date(2026, 11, 30)
        s.add(m.Contract(employee_id=emp.id, country_code="DE", currency="EUR", annual_salary=Decimal("72000"),
                         start_date=date(2026, 12, 1)))  # fmt: skip
        await s.flush()
        nov = await services.run_payroll(s, admin, "DE", date(2026, 11, 1))
        dec = await services.run_payroll(s, admin, "DE", date(2026, 12, 1))
        gross = {
            r: await s.scalar(
                select(m.Payslip.gross).where(m.Payslip.payroll_run_id == r, m.Payslip.employee_id == emp.id)
            )
            for r in (nov.id, dec.id)
        }
    assert gross == {nov.id: Decimal("5000.00"), dec.id: Decimal("6000.00")}


async def test_run_payroll_errors_without_contracts_or_for_employees(session):
    async with session() as s, s.begin():
        with pytest.raises(services.DomainError, match="no active contracts"):
            await services.run_payroll(s, await admin_of(s), "SG", date(2001, 1, 1))
        with pytest.raises(services.NotAllowed):
            await services.run_payroll(s, await first_employee_viewer(s), "SG", date(2026, 12, 1))
