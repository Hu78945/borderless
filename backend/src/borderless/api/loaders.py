"""Per-request DataLoaders. Each batch function issues ONE query for all keys collected in a tick.

With batching off (BORDERLESS_BATCHING=0) every loader gets max_batch_size=1 and no cache, so each parent
issues its own query: the classic N+1 shape, kept so the benchmark and tests can measure the difference."""

from collections import defaultdict
from collections.abc import Callable, Hashable, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload
from strawberry.dataloader import DataLoader

from ..models import Contract, Country, Employee, LeaveRequest, PayrollRun, Payslip


def _by(rows: Sequence, keys: list, key: Callable[[object], Hashable], many: bool):
    if many:
        groups = defaultdict(list)
        for r in rows:
            groups[key(r)].append(r)
        return [groups.get(k, []) for k in keys]
    index = {key(r): r for r in rows}
    return [index.get(k) for k in keys]


class Loaders:
    def __init__(self, sessionmaker, batching: bool = True):
        self._sm = sessionmaker
        opts = {} if batching else {"max_batch_size": 1, "cache": False}
        self.country = DataLoader(self._countries, **opts)
        self.employee = DataLoader(self._employees, **opts)
        self.contracts_by_employee = DataLoader(self._contracts, **opts)
        self.payslips_by_employee = DataLoader(self._payslips_by_employee, **opts)
        self.payslips_by_run = DataLoader(self._payslips_by_run, **opts)
        self.leave_by_employee = DataLoader(self._leave, **opts)
        self.run_totals = DataLoader(self._run_totals, **opts)

    async def _all(self, stmt):
        # Own short-lived session per batch: Strawberry resolves sibling fields concurrently and one
        # AsyncSession must not be used by two coroutines at once.
        async with self._sm() as s:
            return (await s.execute(stmt)).unique().scalars().all()

    async def _countries(self, codes):
        return _by(await self._all(select(Country).where(Country.code.in_(codes))), codes, lambda r: r.code, False)

    async def _employees(self, ids):
        return _by(await self._all(select(Employee).where(Employee.id.in_(ids))), ids, lambda r: r.id, False)

    async def _contracts(self, ids):
        stmt = select(Contract).where(Contract.employee_id.in_(ids)).order_by(Contract.start_date.desc())
        return _by(await self._all(stmt), ids, lambda r: r.employee_id, True)

    async def _payslips_by_employee(self, ids):
        stmt = (
            select(Payslip)
            .join(Payslip.run)
            .options(joinedload(Payslip.run))
            .where(Payslip.employee_id.in_(ids))
            .order_by(PayrollRun.period.desc())
        )
        return _by(await self._all(stmt), ids, lambda r: r.employee_id, True)

    async def _payslips_by_run(self, ids):
        stmt = (
            select(Payslip)
            .options(joinedload(Payslip.run))
            .where(Payslip.payroll_run_id.in_(ids))
            .order_by(Payslip.employee_id)
        )
        return _by(await self._all(stmt), ids, lambda r: r.payroll_run_id, True)

    async def _leave(self, ids):
        stmt = select(LeaveRequest).where(LeaveRequest.employee_id.in_(ids)).order_by(LeaveRequest.start_date.desc())
        return _by(await self._all(stmt), ids, lambda r: r.employee_id, True)

    async def _run_totals(self, ids):
        stmt = (
            select(
                Payslip.payroll_run_id,
                func.count(),
                func.sum(Payslip.gross),
                func.sum(Payslip.employer_tax),
                func.sum(Payslip.income_tax),
                func.sum(Payslip.net),
            )
            .where(Payslip.payroll_run_id.in_(ids))
            .group_by(Payslip.payroll_run_id)
        )
        async with self._sm() as s:
            rows = (await s.execute(stmt)).all()
        return _by(rows, ids, lambda r: r[0], False)
