"""Business operations shared by GraphQL mutations, REST and the seeder. Inputs are validated with Pydantic;
rule violations raise DomainError (a field + message), authorisation failures raise NotAllowed."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import Viewer
from .models import Contract, Country, Employee, LeaveRequest, LeaveStatus, LeaveType, PayrollRun, Payslip
from .rules import business_days, compute_payslip, contract_active_in, month_bounds

MAX_LEAVE_DAYS = 30


class DomainError(Exception):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field, self.message = field, message


class NotAllowed(Exception):
    pass


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


class HireInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: Name
    email: Annotated[
        str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    ]
    job_title: Name
    country_code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    annual_salary: Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=2)]
    start_date: date


class LeaveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    leave_type: LeaveType
    start_date: date
    end_date: date
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""

    @model_validator(mode="after")
    def _order(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


def _require_admin(viewer: Viewer) -> None:
    if not viewer.is_admin:
        raise NotAllowed("company admin role required")


async def hire_employee(s: AsyncSession, viewer: Viewer, data: HireInput) -> Employee:
    _require_admin(viewer)
    country = await s.get(Country, data.country_code)
    if country is None:
        raise DomainError("countryCode", f"unsupported country {data.country_code}")
    if await s.scalar(select(Employee.id).where(Employee.email == data.email)):
        raise DomainError("email", "an employee with this email already exists")
    emp = Employee(
        company_id=viewer.company_id,
        full_name=data.full_name,
        email=data.email,
        job_title=data.job_title,
        country_code=country.code,
        start_date=data.start_date,
    )
    s.add(emp)
    await s.flush()
    s.add(
        Contract(
            employee_id=emp.id,
            country_code=country.code,
            currency=country.currency,  # the contract is always paid in the country's currency
            annual_salary=data.annual_salary,
            start_date=data.start_date,
        )
    )
    await s.flush()
    return emp


async def submit_leave(s: AsyncSession, viewer: Viewer, data: LeaveInput, *, today: date) -> LeaveRequest:
    if viewer.employee_id is None:
        raise NotAllowed("only employees can request leave for themselves")
    if data.start_date < today:
        raise DomainError("startDate", "leave cannot start in the past")
    days = business_days(data.start_date, data.end_date)
    if days == 0:
        raise DomainError("endDate", "the range contains no working days")
    if days > MAX_LEAVE_DAYS:
        raise DomainError("endDate", f"at most {MAX_LEAVE_DAYS} working days per request")
    active = LeaveRequest.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED])
    overlap = await s.scalar(
        select(LeaveRequest.id).where(
            LeaveRequest.employee_id == viewer.employee_id,
            active,
            LeaveRequest.start_date <= data.end_date,
            LeaveRequest.end_date >= data.start_date,
        )
    )
    if overlap:
        raise DomainError("startDate", "overlaps an existing pending or approved request")
    if data.leave_type is LeaveType.ANNUAL:
        emp = await s.get(Employee, viewer.employee_id)
        allowance = await s.scalar(select(Country.annual_leave_days).where(Country.code == emp.country_code))
        used = await s.scalar(
            select(func.coalesce(func.sum(LeaveRequest.days), 0)).where(
                LeaveRequest.employee_id == viewer.employee_id,
                LeaveRequest.leave_type == LeaveType.ANNUAL,
                active,
                func.extract("year", LeaveRequest.start_date) == data.start_date.year,
            )
        )
        if used + days > allowance:
            raise DomainError("endDate", f"exceeds annual allowance: {allowance - used} of {allowance} days left")
    req = LeaveRequest(
        employee_id=viewer.employee_id,
        leave_type=data.leave_type,
        start_date=data.start_date,
        end_date=data.end_date,
        days=days,
        reason=data.reason,
        status=LeaveStatus.PENDING,
    )
    s.add(req)
    await s.flush()
    return req


async def decide_leave(s: AsyncSession, viewer: Viewer, request_id: int, approve: bool) -> LeaveRequest:
    _require_admin(viewer)
    req = await s.get(LeaveRequest, request_id, with_for_update=True)
    emp = await s.get(Employee, req.employee_id) if req else None
    if req is None or emp.company_id != viewer.company_id:
        raise DomainError("id", "leave request not found")  # same answer for other companies' rows
    if req.status is not LeaveStatus.PENDING:
        raise DomainError("id", f"request is already {req.status.value}")
    req.status = LeaveStatus.APPROVED if approve else LeaveStatus.REJECTED
    req.decided_by_user_id = viewer.user_id
    await s.flush()
    return req


async def run_payroll(s: AsyncSession, viewer: Viewer, country_code: str, period: date) -> PayrollRun:
    _require_admin(viewer)
    period = period.replace(day=1)
    country = await s.get(Country, country_code)
    if country is None:
        raise DomainError("countryCode", f"unsupported country {country_code}")
    exists = await s.scalar(
        select(PayrollRun.id).where(
            PayrollRun.company_id == viewer.company_id,
            PayrollRun.country_code == country_code,
            PayrollRun.period == period,
        )
    )
    if exists:
        raise DomainError("period", f"payroll for {country_code} {period:%Y-%m} has already been run")
    first, last = month_bounds(period)
    contracts = (
        await s.scalars(
            select(Contract)
            .join(Employee, Employee.id == Contract.employee_id)
            .where(
                Employee.company_id == viewer.company_id,
                Contract.country_code == country_code,
                Contract.start_date <= last,
                (Contract.end_date.is_(None)) | (Contract.end_date >= first),
            )
            .order_by(Contract.employee_id, Contract.start_date)
        )
    ).all()
    # The latest active contract per employee wins (a raise mid-history ends the old contract).
    latest = {c.employee_id: c for c in contracts if contract_active_in(c.start_date, c.end_date, period)}
    if not latest:
        raise DomainError("countryCode", f"no active contracts in {country_code} for {period:%Y-%m}")
    run = PayrollRun(company_id=viewer.company_id, country_code=country_code, period=period, currency=country.currency)
    s.add(run)
    await s.flush()
    for c in latest.values():
        line = compute_payslip(
            c.annual_salary, employer_rate=country.employer_tax_rate, income_rate=country.income_tax_rate
        )
        s.add(
            Payslip(
                payroll_run_id=run.id,
                employee_id=c.employee_id,
                gross=line.gross,
                employer_tax=line.employer_tax,
                income_tax=line.income_tax,
                net=line.net,
            )
        )
    await s.flush()
    return run
