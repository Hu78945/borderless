"""Query depth, alias and cost limits reject abusive queries before any resolver runs."""

from borderless.api.schema import build_schema
from borderless.config import Settings

from .conftest import ADMIN, gql


async def test_depth_limit(client):
    def query(hops: int) -> str:
        inner = "id"
        for _ in range(hops):
            inner = f"employee {{ leaveRequests {{ {inner} }} }}"
        return f"{{ leaveRequests {{ edges {{ node {{ {inner} }} }} }} }}"

    assert "errors" not in await gql(client, query(2), as_=ADMIN)
    body = await gql(client, query(3), as_=ADMIN)
    assert "exceeds maximum operation depth of 8" in body["errors"][0]["message"]


async def test_alias_limit(client):
    q = "{ " + " ".join(f"a{i}: countries {{ code }}" for i in range(16)) + " }"
    body = await gql(client, q, as_=ADMIN)
    assert "aliases" in body["errors"][0]["message"].lower()


async def test_cost_limit_counts_page_size_and_treats_variables_as_worst_case():
    schema = build_schema(Settings(max_cost=200))
    ok = "{ employees(first: 10) { edges { node { id fullName country { code name } } } } }"
    too_big = "{ employees(first: 100) { edges { node { id fullName country { code name } } } } }"
    via_var = "query($n: Int!) { employees(first: $n) { edges { node { id } } } }"
    assert "Query cost" not in str((await schema.execute(ok)).errors)
    for q in (too_big, via_var):
        res = await schema.execute(q, variable_values={"n": 1})
        assert res.errors and "exceeds the limit of 200" in res.errors[0].message


async def test_cost_limit_follows_fragments():
    schema = build_schema(Settings(max_cost=100))
    q = """{ employees(first: 50) { edges { node { ...F } } } }
           fragment F on Employee { id fullName jobTitle email }"""
    res = await schema.execute(q)
    assert res.errors and "Query cost" in res.errors[0].message
