from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

import strawberry
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from strawberry.extensions import AddValidationRules, MaxAliasesLimiter, QueryDepthLimiter
from strawberry.fastapi import BaseContext
from strawberry.permission import BasePermission
from strawberry.types import Info

from .. import models as m
from .. import services
from ..auth import Viewer
from ..config import Settings
from .limits import query_cost_rule
from .loaders import Loaders
from .pagination import Connection, paginate

LeaveStatus = strawberry.enum(m.LeaveStatus, name="LeaveStatus")
LeaveType = strawberry.enum(m.LeaveType, name="LeaveType")
Role = strawberry.enum(m.Role, name="Role")


class Context(BaseContext):
    def __init__(self, viewer: Viewer | None, sessionmaker, settings: Settings):
        super().__init__()
        self.viewer, self.sm, self.settings = viewer, sessionmaker, settings
        self.loaders = Loaders(sessionmaker, batching=settings.batching)


Ctx = Info[Context, None]


# ---------- permissions ----------


class IsAuthenticated(BasePermission):
    message = "Sign in required."

    def has_permission(self, source, info: Ctx, **kw) -> bool:
        return info.context.viewer is not None


class IsAdmin(BasePermission):
    message = "Company admin role required."

    def has_permission(self, source, info: Ctx, **kw) -> bool:
        return info.context.viewer is not None and info.context.viewer.is_admin


class CanSeePrivate(BasePermission):
    """Field-level: salary, contracts, payslips and leave are visible to the company admin or the employee."""

    message = "Not allowed to view this employee's private data."

    def has_permission(self, source: "Employee", info: Ctx, **kw) -> bool:
        v = info.context.viewer
        return v is not None and v.can_see_private(source.company_id, int(source.id))


# ---------- types ----------


@strawberry.type
class Country:
    code: str
    name: str
    currency: str
    employer_tax_rate: Decimal = strawberry.field(description="Illustrative flat rate, not tax law.")
    income_tax_rate: Decimal = strawberry.field(description="Illustrative flat rate, not tax law.")
    annual_leave_days: int

    @classmethod
    def of(cls, r: m.Country) -> "Country":
        return cls(code=r.code, name=r.name, currency=r.currency, employer_tax_rate=r.employer_tax_rate,
                   income_tax_rate=r.income_tax_rate, annual_leave_days=r.annual_leave_days)  # fmt: skip


@strawberry.type
class Contract:
    id: strawberry.ID
    country_code: str
    currency: str
    annual_salary: Decimal
    start_date: date
    end_date: date | None

    @strawberry.field
    def is_active(self) -> bool:
        return self.end_date is None

    @classmethod
    def of(cls, r: m.Contract) -> "Contract":
        return cls(id=strawberry.ID(str(r.id)), country_code=r.country_code, currency=r.currency,
                   annual_salary=r.annual_salary, start_date=r.start_date, end_date=r.end_date)  # fmt: skip


@strawberry.type
class Payslip:
    id: strawberry.ID
    period: date
    currency: str
    gross: Decimal
    employer_tax: Decimal
    income_tax: Decimal
    net: Decimal
    employee_id: strawberry.Private[int]

    @strawberry.field
    async def employee(self, info: Ctx) -> "Employee":
        return Employee.of(await info.context.loaders.employee.load(self.employee_id))

    @classmethod
    def of(cls, r: m.Payslip) -> "Payslip":
        return cls(id=strawberry.ID(str(r.id)), period=r.run.period, currency=r.run.currency, gross=r.gross,
                   employer_tax=r.employer_tax, income_tax=r.income_tax, net=r.net,
                   employee_id=r.employee_id)  # fmt: skip


@strawberry.type
class LeaveRequest:
    id: strawberry.ID
    leave_type: LeaveType
    start_date: date
    end_date: date
    days: int
    reason: str
    status: LeaveStatus
    created_at: datetime
    employee_id: strawberry.Private[int]

    @strawberry.field
    async def employee(self, info: Ctx) -> "Employee":
        return Employee.of(await info.context.loaders.employee.load(self.employee_id))

    @classmethod
    def of(cls, r: m.LeaveRequest) -> "LeaveRequest":
        return cls(id=strawberry.ID(str(r.id)), leave_type=r.leave_type, start_date=r.start_date,
                   end_date=r.end_date, days=r.days, reason=r.reason, status=r.status,
                   created_at=r.created_at, employee_id=r.employee_id)  # fmt: skip


@strawberry.type
class Employee:
    id: strawberry.ID
    full_name: str
    email: str
    job_title: str
    start_date: date
    country_code: str
    company_id: strawberry.Private[int]

    @strawberry.field
    async def country(self, info: Ctx) -> Country:
        return Country.of(await info.context.loaders.country.load(self.country_code))

    @strawberry.field(permission_classes=[CanSeePrivate])
    async def contracts(self, info: Ctx) -> list[Contract] | None:
        return [Contract.of(c) for c in await info.context.loaders.contracts_by_employee.load(int(self.id))]

    @strawberry.field(permission_classes=[CanSeePrivate])
    async def current_contract(self, info: Ctx) -> Contract | None:
        rows = await info.context.loaders.contracts_by_employee.load(int(self.id))
        active = [c for c in rows if c.end_date is None]
        return Contract.of(active[0]) if active else None

    @strawberry.field(permission_classes=[CanSeePrivate], description="Newest first.")
    async def payslips(self, info: Ctx) -> list[Payslip] | None:
        return [Payslip.of(p) for p in await info.context.loaders.payslips_by_employee.load(int(self.id))]

    @strawberry.field(permission_classes=[CanSeePrivate], description="Newest first.")
    async def leave_requests(self, info: Ctx) -> list[LeaveRequest] | None:
        return [LeaveRequest.of(r) for r in await info.context.loaders.leave_by_employee.load(int(self.id))]

    @classmethod
    def of(cls, r: m.Employee) -> "Employee":
        return cls(id=strawberry.ID(str(r.id)), full_name=r.full_name, email=r.email, job_title=r.job_title,
                   start_date=r.start_date, country_code=r.country_code, company_id=r.company_id)  # fmt: skip


@strawberry.type
class PayrollTotals:
    headcount: int
    gross: Decimal
    employer_tax: Decimal
    income_tax: Decimal
    net: Decimal

    @strawberry.field(description="Gross pay plus employer tax.")
    def employer_cost(self) -> Decimal:
        return self.gross + self.employer_tax


@strawberry.type
class PayrollRun:
    id: strawberry.ID
    period: date
    currency: str
    country_code: str
    created_at: datetime

    @strawberry.field
    async def country(self, info: Ctx) -> Country:
        return Country.of(await info.context.loaders.country.load(self.country_code))

    @strawberry.field
    async def totals(self, info: Ctx) -> PayrollTotals:
        row = await info.context.loaders.run_totals.load(int(self.id))
        _, n, g, et, it, net = row or (None, 0, Decimal(0), Decimal(0), Decimal(0), Decimal(0))
        return PayrollTotals(headcount=n, gross=g, employer_tax=et, income_tax=it, net=net)

    @strawberry.field
    async def payslips(self, info: Ctx) -> list[Payslip]:
        return [Payslip.of(p) for p in await info.context.loaders.payslips_by_run.load(int(self.id))]

    @classmethod
    def of(cls, r: m.PayrollRun) -> "PayrollRun":
        return cls(id=strawberry.ID(str(r.id)), period=r.period, currency=r.currency, country_code=r.country_code,
                   created_at=r.created_at)  # fmt: skip


@strawberry.type
class Me:
    role: Role
    company_name: str
    employee: Employee | None


@strawberry.input
class EmployeeFilter:
    country_code: str | None = None
    search: str | None = strawberry.field(default=None, description="Case-insensitive match on name, title or email.")


# ---------- typed mutation errors ----------


@strawberry.type
class FieldError:
    field: str
    message: str


@strawberry.type
class ValidationError:
    message: str
    field_errors: list[FieldError]


@strawberry.type
class NotAllowedError:
    message: str


@strawberry.type
class HireEmployeeSuccess:
    employee: Employee


@strawberry.type
class LeaveRequestSuccess:
    leave_request: LeaveRequest


@strawberry.type
class RunPayrollSuccess:
    payroll_run: PayrollRun


HireEmployeeResult = Annotated[
    HireEmployeeSuccess | ValidationError | NotAllowedError, strawberry.union("HireEmployeeResult")
]
LeaveRequestResult = Annotated[
    LeaveRequestSuccess | ValidationError | NotAllowedError, strawberry.union("LeaveRequestResult")
]
RunPayrollResult = Annotated[
    RunPayrollSuccess | ValidationError | NotAllowedError, strawberry.union("RunPayrollResult")
]


@strawberry.input
class HireEmployeeInput:
    full_name: str
    email: str
    job_title: str
    country_code: str
    annual_salary: Decimal
    start_date: date


@strawberry.input
class LeaveRequestInput:
    leave_type: LeaveType
    start_date: date
    end_date: date
    reason: str = ""


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(w.title() for w in rest)


async def _mutate(info: Ctx, op):
    """Run a service call in one transaction and map failures to typed results instead of top-level errors."""
    viewer = info.context.viewer
    if viewer is None:
        return NotAllowedError(message="Sign in required.")
    try:
        async with info.context.sm() as s, s.begin():
            return await op(s, viewer)
    except PydanticValidationError as e:
        errs = [
            FieldError(field=_camel(str(x["loc"][0])) if x["loc"] else "input", message=x["msg"]) for x in e.errors()
        ]
        return ValidationError(message="Invalid input.", field_errors=errs)
    except services.DomainError as e:
        return ValidationError(message=e.message, field_errors=[FieldError(field=e.field, message=e.message)])
    except services.NotAllowed as e:
        return NotAllowedError(message=str(e))
    except IntegrityError:  # a concurrent request won a unique constraint race
        return ValidationError(message="Conflicts with a concurrent change; retry.", field_errors=[])


# ---------- root types ----------


@strawberry.type
class Query:
    @strawberry.field(permission_classes=[IsAuthenticated])
    async def me(self, info: Ctx) -> Me:
        v = info.context.viewer
        async with info.context.sm() as s:
            company = await s.get(m.Company, v.company_id)
            emp = await s.get(m.Employee, v.employee_id) if v.employee_id else None
        return Me(role=v.role, company_name=company.name, employee=Employee.of(emp) if emp else None)

    @strawberry.field(permission_classes=[IsAuthenticated])
    async def countries(self, info: Ctx) -> list[Country]:
        async with info.context.sm() as s:
            return [Country.of(c) for c in await s.scalars(select(m.Country).order_by(m.Country.name))]

    @strawberry.field(permission_classes=[IsAuthenticated], description="The viewer's company directory.")
    async def employees(
        self, info: Ctx, first: int = 25, after: str | None = None, filter: EmployeeFilter | None = None
    ) -> Connection[Employee]:
        stmt = select(m.Employee).where(m.Employee.company_id == info.context.viewer.company_id)
        if filter and filter.country_code:
            stmt = stmt.where(m.Employee.country_code == filter.country_code)
        if filter and filter.search and filter.search.strip():
            q = filter.search.strip()
            stmt = stmt.where(
                m.Employee.full_name.icontains(q, autoescape=True)
                | m.Employee.job_title.icontains(q, autoescape=True)
                | m.Employee.email.icontains(q, autoescape=True)
            )
        return await paginate(info.context.sm, stmt, [m.Employee.full_name, m.Employee.id], first=first, after=after,
                              max_page=info.context.settings.max_page_size, to_node=Employee.of)  # fmt: skip

    @strawberry.field(permission_classes=[IsAuthenticated])
    async def employee(self, info: Ctx, id: strawberry.ID) -> Employee | None:
        async with info.context.sm() as s:
            row = await s.get(m.Employee, int(id))
        # Row-level: another company's employee is indistinguishable from a missing one.
        return Employee.of(row) if row and row.company_id == info.context.viewer.company_id else None

    @strawberry.field(permission_classes=[IsAuthenticated], description="Admins: the company. Employees: own.")
    async def leave_requests(
        self, info: Ctx, status: LeaveStatus | None = None, first: int = 25, after: str | None = None
    ) -> Connection[LeaveRequest]:
        v = info.context.viewer
        stmt = select(m.LeaveRequest)
        if v.is_admin:
            stmt = stmt.join(m.Employee, m.Employee.id == m.LeaveRequest.employee_id).where(
                m.Employee.company_id == v.company_id
            )
        else:
            stmt = stmt.where(m.LeaveRequest.employee_id == v.employee_id)
        if status:
            stmt = stmt.where(m.LeaveRequest.status == status)
        return await paginate(info.context.sm, stmt, [m.LeaveRequest.id], first=first, after=after, desc=True,
                              max_page=info.context.settings.max_page_size, to_node=LeaveRequest.of)  # fmt: skip

    @strawberry.field(permission_classes=[IsAdmin])
    async def payroll_runs(
        self, info: Ctx, first: int = 25, after: str | None = None, country_code: str | None = None
    ) -> Connection[PayrollRun]:
        stmt = select(m.PayrollRun).where(m.PayrollRun.company_id == info.context.viewer.company_id)
        if country_code:
            stmt = stmt.where(m.PayrollRun.country_code == country_code)
        return await paginate(info.context.sm, stmt, [m.PayrollRun.period, m.PayrollRun.id], first=first,
                              after=after, desc=True, max_page=info.context.settings.max_page_size,
                              to_node=PayrollRun.of)  # fmt: skip

    @strawberry.field(permission_classes=[IsAdmin])
    async def payroll_run(self, info: Ctx, id: strawberry.ID) -> PayrollRun | None:
        async with info.context.sm() as s:
            row = await s.get(m.PayrollRun, int(id))
        return PayrollRun.of(row) if row and row.company_id == info.context.viewer.company_id else None


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def hire_employee(self, info: Ctx, input: HireEmployeeInput) -> HireEmployeeResult:
        async def op(s, v):
            data = services.HireInput.model_validate(strawberry.asdict(input))
            return HireEmployeeSuccess(employee=Employee.of(await services.hire_employee(s, v, data)))

        return await _mutate(info, op)

    @strawberry.mutation
    async def submit_leave_request(self, info: Ctx, input: LeaveRequestInput) -> LeaveRequestResult:
        async def op(s, v):
            data = services.LeaveInput.model_validate(strawberry.asdict(input))
            req = await services.submit_leave(s, v, data, today=date.today())
            await s.refresh(req)
            return LeaveRequestSuccess(leave_request=LeaveRequest.of(req))

        return await _mutate(info, op)

    @strawberry.mutation
    async def decide_leave_request(self, info: Ctx, id: strawberry.ID, approve: bool) -> LeaveRequestResult:
        async def op(s, v):
            req = await services.decide_leave(s, v, int(id), approve)
            return LeaveRequestSuccess(leave_request=LeaveRequest.of(req))

        return await _mutate(info, op)

    @strawberry.mutation
    async def run_payroll(self, info: Ctx, country_code: str, period: date) -> RunPayrollResult:
        async def op(s, v):
            run = await services.run_payroll(s, v, country_code, period)
            await s.refresh(run)
            return RunPayrollSuccess(payroll_run=PayrollRun.of(run))

        return await _mutate(info, op)


def build_schema(settings: Settings) -> strawberry.Schema:
    return strawberry.Schema(
        query=Query,
        mutation=Mutation,
        extensions=[
            lambda: QueryDepthLimiter(max_depth=settings.max_depth),
            lambda: MaxAliasesLimiter(max_alias_count=15),
            lambda: AddValidationRules([query_cost_rule(settings.max_cost, settings.max_page_size)]),
        ],
    )


schema = build_schema(Settings())

if __name__ == "__main__":  # python -m borderless.api.schema > schema.graphql
    print(schema.as_str())
