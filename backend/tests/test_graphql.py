"""GraphQL queries and mutations end to end: HTTP -> Strawberry -> Postgres."""

from datetime import date, timedelta

from .conftest import ADMIN, EMP1, gql

PAGE = """query($first: Int!, $after: String, $filter: EmployeeFilter) {
  employees(first: $first, after: $after, filter: $filter) {
    totalCount pageInfo { hasNextPage endCursor } edges { cursor node { id fullName countryCode } } } }"""


async def test_unauthenticated_queries_are_rejected(client):
    body = await gql(client, "{ employees { totalCount } }")
    assert body["data"] is None and body["errors"][0]["message"] == "Sign in required."


async def test_cursor_pagination_walks_every_row_once_in_name_order(client):
    seen, after = [], None
    while True:
        conn = (await gql(client, PAGE, {"first": 5, "after": after}, as_=ADMIN))["data"]["employees"]
        seen += [(e["node"]["fullName"], int(e["node"]["id"])) for e in conn["edges"]]
        if not conn["pageInfo"]["hasNextPage"]:
            break
        after = conn["pageInfo"]["endCursor"]
    assert len(seen) == len(set(seen)) == conn["totalCount"] == 12
    assert seen == sorted(seen)


async def test_pagination_rejects_bad_page_size_and_cursor(client):
    for variables, msg in [({"first": 0}, "between 1 and 100"), ({"first": 101}, "between 1 and 100"),
                           ({"first": 5, "after": "bm90LWpzb24"}, "Invalid cursor")]:  # fmt: skip
        body = await gql(client, PAGE, variables, as_=ADMIN)
        assert msg in body["errors"][0]["message"]


async def test_directory_filters_by_country_and_search(client):
    all_ = (await gql(client, PAGE, {"first": 100}, as_=ADMIN))["data"]["employees"]["edges"]
    code = all_[0]["node"]["countryCode"]
    by_country = (await gql(client, PAGE, {"first": 100, "filter": {"countryCode": code}}, as_=ADMIN))["data"]
    assert {e["node"]["countryCode"] for e in by_country["employees"]["edges"]} == {code}
    assert by_country["employees"]["totalCount"] == sum(e["node"]["countryCode"] == code for e in all_)
    name = all_[3]["node"]["fullName"]
    hits = (await gql(client, PAGE, {"first": 100, "filter": {"search": name.upper()}}, as_=ADMIN))["data"]
    assert name in [e["node"]["fullName"] for e in hits["employees"]["edges"]]
    # LIKE wildcards in user input are escaped, not interpreted.
    none = (await gql(client, PAGE, {"first": 100, "filter": {"search": "%"}}, as_=ADMIN))["data"]
    assert none["employees"]["totalCount"] == 0


HIRE = """mutation($input: HireEmployeeInput!) { hireEmployee(input: $input) {
  __typename
  ... on HireEmployeeSuccess { employee { id fullName country { currency } currentContract { currency annualSalary } } }
  ... on ValidationError { message fieldErrors { field message } }
  ... on NotAllowedError { message } } }"""


def hire_input(**kw):
    return {"fullName": "Mei Tan", "email": "mei.tan@acme.example", "jobTitle": "Payroll Specialist",
            "countryCode": "SG", "annualSalary": "84000", "startDate": "2027-01-04"} | kw  # fmt: skip


async def test_hire_employee_success(client):
    r = (await gql(client, HIRE, {"input": hire_input()}, as_=ADMIN))["data"]["hireEmployee"]
    assert r["__typename"] == "HireEmployeeSuccess"
    assert r["employee"]["currentContract"] == {"currency": "SGD", "annualSalary": "84000.00"}


async def test_hire_employee_returns_typed_field_errors(client):
    bad = hire_input(email="nope", annualSalary="-5", countryCode="sg")
    r = (await gql(client, HIRE, {"input": bad}, as_=ADMIN))["data"]["hireEmployee"]
    assert r["__typename"] == "ValidationError"
    assert {f["field"] for f in r["fieldErrors"]} == {"email", "annualSalary", "countryCode"}
    r = (await gql(client, HIRE, {"input": hire_input(countryCode="ZZ")}, as_=ADMIN))["data"]["hireEmployee"]
    assert r["fieldErrors"] == [{"field": "countryCode", "message": "unsupported country ZZ"}]


async def test_hire_employee_not_allowed_for_employees_or_anonymous(client):
    r = (await gql(client, HIRE, {"input": hire_input()}, as_=EMP1))["data"]["hireEmployee"]
    assert r == {"__typename": "NotAllowedError", "message": "company admin role required"}
    r = (await gql(client, HIRE, {"input": hire_input()}))["data"]["hireEmployee"]
    assert r["__typename"] == "NotAllowedError"


SUBMIT = """mutation($input: LeaveRequestInput!) { submitLeaveRequest(input: $input) { __typename
  ... on LeaveRequestSuccess { leaveRequest { id days status employee { fullName } } }
  ... on ValidationError { fieldErrors { field message } } } }"""
DECIDE = """mutation($id: ID!, $approve: Boolean!) { decideLeaveRequest(id: $id, approve: $approve) { __typename
  ... on LeaveRequestSuccess { leaveRequest { status } } ... on ValidationError { message }
  ... on NotAllowedError { message } } }"""
QUEUE = "{ leaveRequests(status: PENDING, first: 100) { edges { node { id employee { email } } } } }"


def next_monday() -> date:
    d = date.today() + timedelta(days=400)  # far enough out to avoid seeded requests
    return d + timedelta(days=(7 - d.weekday()) % 7)


async def test_leave_request_workflow_submit_queue_approve(client):
    mon = next_monday()
    inp = {"leaveType": "UNPAID", "startDate": mon.isoformat(), "endDate": (mon + timedelta(days=2)).isoformat()}
    r = (await gql(client, SUBMIT, {"input": inp}, as_=EMP1))["data"]["submitLeaveRequest"]
    assert r["__typename"] == "LeaveRequestSuccess" and r["leaveRequest"]["days"] == 3
    rid = r["leaveRequest"]["id"]
    assert r["leaveRequest"]["status"] == "PENDING"

    queue = (await gql(client, QUEUE, as_=ADMIN))["data"]["leaveRequests"]["edges"]
    assert rid in [e["node"]["id"] for e in queue]

    r = (await gql(client, DECIDE, {"id": rid, "approve": True}, as_=EMP1))["data"]["decideLeaveRequest"]
    assert r["__typename"] == "NotAllowedError"
    r = (await gql(client, DECIDE, {"id": rid, "approve": True}, as_=ADMIN))["data"]["decideLeaveRequest"]
    assert r == {"__typename": "LeaveRequestSuccess", "leaveRequest": {"status": "APPROVED"}}
    r = (await gql(client, DECIDE, {"id": rid, "approve": False}, as_=ADMIN))["data"]["decideLeaveRequest"]
    assert r["__typename"] == "ValidationError" and "already approved" in r["message"]


async def test_leave_request_input_errors_are_typed(client):
    inp = {"leaveType": "ANNUAL", "startDate": "2027-03-10", "endDate": "2027-03-01"}
    r = (await gql(client, SUBMIT, {"input": inp}, as_=EMP1))["data"]["submitLeaveRequest"]
    assert r["__typename"] == "ValidationError"
    assert "end_date must be on or after start_date" in r["fieldErrors"][0]["message"]


RUN = """mutation($c: String!, $p: Date!) { runPayroll(countryCode: $c, period: $p) { __typename
  ... on RunPayrollSuccess { payrollRun { period currency totals { headcount gross employerTax net employerCost } } }
  ... on ValidationError { message } } }"""


async def test_run_payroll_and_duplicate_period(client):
    code = (await gql(client, PAGE, {"first": 1}, as_=ADMIN))["data"]["employees"]["edges"][0]["node"]["countryCode"]
    r = (await gql(client, RUN, {"c": code, "p": "2026-11-15"}, as_=ADMIN))["data"]["runPayroll"]
    assert r["__typename"] == "RunPayrollSuccess"
    t = r["payrollRun"]["totals"]
    assert r["payrollRun"]["period"] == "2026-11-01" and t["headcount"] >= 1
    from decimal import Decimal

    assert Decimal(t["employerCost"]) == Decimal(t["gross"]) + Decimal(t["employerTax"])
    r = (await gql(client, RUN, {"c": code, "p": "2026-11-01"}, as_=ADMIN))["data"]["runPayroll"]
    assert r["__typename"] == "ValidationError" and "already been run" in r["message"]
