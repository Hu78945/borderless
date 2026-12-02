"""Deterministic SYNTHETIC seed data. Every person, company and salary here is generated; tax rates are
illustrative flat rates, not real statutory rates."""

import asyncio
import contextlib
import random
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from . import services
from .auth import Viewer, hash_password
from .config import Settings
from .db import make_engine, make_sessionmaker
from .models import Base, Company, Contract, Country, Employee, LeaveRequest, LeaveStatus, LeaveType, Role, User
from .rules import business_days

DEMO_PASSWORD = "demo-password"  # local demo only
ANCHOR = date(2026, 11, 1)  # fixed "now" so the seed is reproducible

# code, name, currency, employer rate, income rate, annual leave days, salary band (annual, local currency)
COUNTRIES = [
    ("AU", "Australia", "AUD", "0.1150", "0.2500", 20, (90_000, 190_000)),
    ("SG", "Singapore", "SGD", "0.1700", "0.1000", 14, (70_000, 180_000)),
    ("JP", "Japan", "JPY", "0.1500", "0.2000", 10, (6_000_000, 14_000_000)),
    ("IN", "India", "INR", "0.1200", "0.1500", 18, (1_500_000, 5_500_000)),
    ("PH", "Philippines", "PHP", "0.1000", "0.1500", 15, (900_000, 3_000_000)),
    ("PK", "Pakistan", "PKR", "0.0600", "0.1000", 14, (2_400_000, 9_000_000)),
    ("GB", "United Kingdom", "GBP", "0.1380", "0.2200", 25, (45_000, 120_000)),
    ("DE", "Germany", "EUR", "0.2100", "0.3000", 25, (55_000, 130_000)),
]
FIRST = [
    "Aiko",
    "Amir",
    "Ana",
    "Arjun",
    "Bea",
    "Chen",
    "Dara",
    "Eli",
    "Farah",
    "Hana",
    "Ivan",
    "Jae",
    "Kai",
    "Lena",
    "Maya",
    "Noor",
    "Omar",
    "Priya",
    "Ravi",
    "Sana",
    "Tao",
    "Uma",
    "Wei",
    "Yusuf",
    "Zara",
]  # noqa: E501
LAST = [
    "Ahmed",
    "Bauer",
    "Cruz",
    "Das",
    "Evans",
    "Fujita",
    "Gill",
    "Haddad",
    "Iqbal",
    "Jones",
    "Kim",
    "Lee",
    "Mehta",
    "Nakamura",
    "Ortiz",
    "Patel",
    "Qureshi",
    "Reyes",
    "Santos",
    "Tan",
    "Ueda",
    "Wong",
    "Yamada",
    "Zhang",
]  # noqa: E501
TITLES = ["Software Engineer", "Senior Software Engineer", "Product Designer", "Payroll Specialist",
          "Data Analyst", "Account Executive", "Customer Success Manager", "Engineering Manager"]  # fmt: skip


async def reset(session: AsyncSession) -> None:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    await session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


async def seed(session: AsyncSession, *, sizes: tuple[int, ...] = (240, 30), months: int = 3, rng_seed: int = 42):
    rng = random.Random(rng_seed)
    pw = hash_password(DEMO_PASSWORD)
    bands = {}
    for code, name, cur, er, ir, leave, band in COUNTRIES:
        session.add(Country(code=code, name=name, currency=cur, employer_tax_rate=Decimal(er),
                            income_tax_rate=Decimal(ir), annual_leave_days=leave))  # fmt: skip
        bands[code] = band
    companies = [Company(name=n) for n in ("Acme Robotics (synthetic)", "Globex Analytics (synthetic)")][: len(sizes)]
    session.add_all(companies)
    await session.flush()

    n = 0
    for company, size in zip(companies, sizes, strict=True):
        slug = company.name.split()[0].lower()
        session.add(User(email=f"admin@{slug}.example", password_hash=pw, role=Role.ADMIN, company_id=company.id))
        for i in range(size):
            n += 1
            code = COUNTRIES[rng.randrange(len(COUNTRIES))][0]
            start = ANCHOR - timedelta(days=rng.randrange(60, 1500))
            emp = Employee(company_id=company.id, full_name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                           email=f"person{n}@{slug}.example", job_title=rng.choice(TITLES),
                           country_code=code, start_date=start)  # fmt: skip
            session.add(emp)
            await session.flush()
            lo, hi = bands[code]
            salary = Decimal(rng.randrange(lo, hi, (hi - lo) // 50 or 1))
            cur = next(c[2] for c in COUNTRIES if c[0] == code)
            if rng.random() < 0.25:  # a raise: old contract ends, new one starts
                raise_on = start + (ANCHOR - start) / 2
                session.add(Contract(employee_id=emp.id, country_code=code, currency=cur, annual_salary=salary,
                                     start_date=start, end_date=raise_on - timedelta(days=1)))  # fmt: skip
                start, salary = raise_on, (salary * Decimal("1.08")).quantize(Decimal("1"))
            session.add(Contract(employee_id=emp.id, country_code=code, currency=cur, annual_salary=salary,
                                 start_date=start))  # fmt: skip
            if i < 2:  # two employees per company can sign in
                session.add(User(email=f"employee{i + 1}@{slug}.example", password_hash=pw, role=Role.EMPLOYEE,
                                 company_id=company.id, employee_id=emp.id))  # fmt: skip
            for k in range(rng.choice((0, 0, 1, 2))):
                ls = ANCHOR + timedelta(days=7 + 21 * k + rng.randrange(0, 7))
                le = ls + timedelta(days=rng.randrange(0, 5))
                days = business_days(ls, le)
                if days:
                    session.add(LeaveRequest(employee_id=emp.id, leave_type=rng.choice(list(LeaveType)),
                                             start_date=ls, end_date=le, days=days, reason="synthetic",
                                             status=rng.choice(list(LeaveStatus))))  # fmt: skip
        await session.flush()

        admin = Viewer(0, Role.ADMIN, company.id, None)
        for m in range(months, 0, -1):
            period = (ANCHOR - timedelta(days=28 * m)).replace(day=1)
            for code, *_ in COUNTRIES:
                with contextlib.suppress(services.DomainError):  # no employees there for this company
                    await services.run_payroll(session, admin, code, period)
    await session.commit()


async def main() -> None:
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    async with make_sessionmaker(engine)() as s:
        await reset(s)
        await seed(s)
    await engine.dispose()
    print("seeded synthetic data; sign in as admin@acme.example /", DEMO_PASSWORD)


if __name__ == "__main__":
    asyncio.run(main())
