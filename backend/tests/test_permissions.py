"""Row-level and field-level authorisation."""

from .conftest import ADMIN, EMP1, OTHER_ADMIN, gql, token

ME = "{ me { role employee { id } } }"
PRIVATE = """query($id: ID!) { employee(id: $id) { fullName contracts { annualSalary }
  payslips { net } leaveRequests { id } } }"""


async def my_id(client, who):
    return (await gql(client, ME, as_=who))["data"]["me"]["employee"]["id"]


async def colleague_id(client, who):
    me = await my_id(client, who)
    q = "{ employees(first: 100) { edges { node { id } } } }"
    return next(
        e["node"]["id"] for e in (await gql(client, q, as_=who))["data"]["employees"]["edges"] if e["node"]["id"] != me
    )


async def test_employee_sees_own_private_fields(client):
    body = await gql(client, PRIVATE, {"id": await my_id(client, EMP1)}, as_=EMP1)
    assert "errors" not in body
    emp = body["data"]["employee"]
    assert emp["contracts"] and len(emp["payslips"]) == 2  # two seeded months


async def test_employee_cannot_see_colleague_salary_payslips_or_leave(client):
    body = await gql(client, PRIVATE, {"id": await colleague_id(client, EMP1)}, as_=EMP1)
    emp = body["data"]["employee"]
    assert emp["fullName"]  # the public directory card is visible
    assert emp["contracts"] is None and emp["payslips"] is None and emp["leaveRequests"] is None
    assert {tuple(e["path"][1:]) for e in body["errors"]} == {("contracts",), ("payslips",), ("leaveRequests",)}


async def test_admin_sees_private_fields_of_own_company_only(client):
    eid = await colleague_id(client, EMP1)
    assert (await gql(client, PRIVATE, {"id": eid}, as_=ADMIN))["data"]["employee"]["payslips"]
    # Another company's admin gets null, not a permission error that would confirm the row exists.
    body = await gql(client, PRIVATE, {"id": eid}, as_=OTHER_ADMIN)
    assert body["data"]["employee"] is None and "errors" not in body


async def test_employee_leave_list_is_row_filtered_to_own_requests(client):
    q = "{ leaveRequests(first: 100) { totalCount edges { node { employee { id } } } } }"
    me = await my_id(client, EMP1)
    mine = (await gql(client, q, as_=EMP1))["data"]["leaveRequests"]
    assert {e["node"]["employee"]["id"] for e in mine["edges"]} <= {me}
    company = (await gql(client, q, as_=ADMIN))["data"]["leaveRequests"]
    assert company["totalCount"] > mine["totalCount"]


async def test_payroll_queries_are_admin_only(client):
    q = "{ payrollRuns(first: 5) { edges { node { id } } } }"
    body = await gql(client, q, as_=EMP1)
    assert body["data"] is None and body["errors"][0]["message"] == "Company admin role required."
    assert (await gql(client, q, as_=ADMIN))["data"]["payrollRuns"]["edges"]


async def test_csv_export_requires_admin_of_the_same_company(client):
    runs = (await gql(client, "{ payrollRuns(first: 1) { edges { node { id } } } }", as_=ADMIN))["data"]
    rid = runs["payrollRuns"]["edges"][0]["node"]["id"]
    url = f"/payroll-runs/{rid}/payslips.csv"
    assert (await client.get(url)).status_code == 401
    for who, status in [(EMP1, 403), (OTHER_ADMIN, 404), (ADMIN, 200)]:
        r = await client.get(url, headers={"authorization": f"Bearer {await token(client, who)}"})
        assert r.status_code == status, who
    assert r.headers["content-type"].startswith("text/csv")
    header, *rows = r.text.strip().splitlines()
    assert header == "employee_id,full_name,period,currency,gross,employer_tax,income_tax,net" and rows


async def test_tampered_token_is_anonymous(client):
    tok = await token(client, ADMIN)
    bad = tok[:-2] + ("AA" if not tok.endswith("AA") else "BB")
    r = await client.post("/graphql", json={"query": ME}, headers={"authorization": f"Bearer {bad}"})
    assert r.json()["errors"][0]["message"] == "Sign in required."
