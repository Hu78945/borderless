"""The N+1 regression test: SQL statements for a nested directory query must not grow with page size."""

import pytest

from .conftest import ADMIN, QueryCounter, make_app, seeded, token

NESTED = """query($n: Int!) { employees(first: $n) { edges { node {
  fullName country { name currency }
  currentContract { annualSalary } contracts { startDate }
  payslips { period net } leaveRequests { status } } } } }"""


async def count_queries(batching: bool, page: int) -> int:
    import httpx

    app = make_app(batching=batching)
    await seeded(app, sizes=(40, 1))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        headers = {"authorization": f"Bearer {await token(c, ADMIN)}"}
        with QueryCounter(app.state.engine) as qc:
            r = await c.post("/graphql", json={"query": NESTED, "variables": {"n": page}}, headers=headers)
    await app.state.engine.dispose()
    assert "errors" not in r.json()
    return qc.n


@pytest.mark.parametrize("page", [10, 40])
async def test_dataloader_keeps_query_count_constant(page):
    # 1 page query + 1 query each for countries, contracts, payslips, leave requests.
    assert await count_queries(batching=True, page=page) == 5


@pytest.mark.parametrize("page", [10, 40])
async def test_without_batching_the_same_query_is_n_plus_one(page):
    # 1 page query + 4 per employee (contracts are shared by contracts/currentContract only when cached).
    assert await count_queries(batching=False, page=page) == 1 + 5 * page
