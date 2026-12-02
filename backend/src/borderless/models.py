"""ORM schema. Money is NUMERIC(14,2); rates are fractions (0.17 = 17%)."""

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


Money = Numeric(14, 2)
Rate = Numeric(5, 4)


class Role(enum.StrEnum):
    ADMIN = "admin"
    EMPLOYEE = "employee"


class LeaveStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class LeaveType(enum.StrEnum):
    ANNUAL = "annual"
    SICK = "sick"
    UNPAID = "unpaid"


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x])


class Country(Base):
    __tablename__ = "countries"
    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str]
    currency: Mapped[str] = mapped_column(String(3))
    # Illustrative flat rates for the demo, not real statutory rates.
    employer_tax_rate: Mapped[Decimal] = mapped_column(Rate)
    income_tax_rate: Mapped[Decimal] = mapped_column(Rate)
    annual_leave_days: Mapped[int]


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    full_name: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)
    job_title: Mapped[str]
    country_code: Mapped[str] = mapped_column(ForeignKey("countries.code"), index=True)
    start_date: Mapped[date]
    # Directory pages are ordered by (full_name, id) within a company.
    __table_args__ = (
        Index("ix_employees_company_name", "company_id", "full_name", "id"),
    )


class Contract(Base):
    __tablename__ = "contracts"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    country_code: Mapped[str] = mapped_column(ForeignKey("countries.code"))
    currency: Mapped[str] = mapped_column(String(3))
    annual_salary: Mapped[Decimal] = mapped_column(Money)
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    __table_args__ = (
        CheckConstraint("annual_salary > 0", name="ck_contract_salary_positive"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_contract_dates"),
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))


class PayrollRun(Base):
    __tablename__ = "payroll_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    country_code: Mapped[str] = mapped_column(ForeignKey("countries.code"))
    period: Mapped[date]  # first day of the month
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    payslips: Mapped[list["Payslip"]] = relationship(back_populates="run")
    __table_args__ = (
        UniqueConstraint("company_id", "country_code", "period", name="uq_run_company_country_period"),
        CheckConstraint("extract(day from period) = 1", name="ck_run_period_first_of_month"),
    )


class Payslip(Base):
    __tablename__ = "payslips"
    id: Mapped[int] = mapped_column(primary_key=True)
    payroll_run_id: Mapped[int] = mapped_column(ForeignKey("payroll_runs.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    gross: Mapped[Decimal] = mapped_column(Money)
    employer_tax: Mapped[Decimal] = mapped_column(Money)
    income_tax: Mapped[Decimal] = mapped_column(Money)
    net: Mapped[Decimal] = mapped_column(Money)
    run: Mapped[PayrollRun] = relationship(back_populates="payslips")
    __table_args__ = (UniqueConstraint("payroll_run_id", "employee_id", name="uq_payslip_run_employee"),)


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    leave_type: Mapped[LeaveType] = mapped_column(_enum(LeaveType, "leave_type"))
    start_date: Mapped[date]
    end_date: Mapped[date]
    days: Mapped[int]
    reason: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[LeaveStatus] = mapped_column(_enum(LeaveStatus, "leave_status"), default=LeaveStatus.PENDING)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    __table_args__ = (CheckConstraint("end_date >= start_date", name="ck_leave_dates"),)
