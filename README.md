# borderless

A small but real slice of an **Employer-of-Record** platform: companies employ people in several countries through
one provider, which holds the employment contracts, runs payroll in local currency, and handles leave. The API is
**GraphQL** (FastAPI + Strawberry) over **PostgreSQL** (SQLAlchemy 2 async + Alembic), with a few **REST** endpoints
where REST fits better (login, health, payslip CSV export). The console is **React + TypeScript** (Vite, urql,
graphql-codegen typed operations) with hand-written CSS.

The interesting parts are the ones that usually go wrong in a GraphQL API: **N+1 queries** (DataLoaders, with a test
that fails if the SQL statement count grows with page size), **authorisation** (row-level by company, field-level
for salary and payslips), **abusive queries** (depth, alias and cost limits) and **errors** (typed result unions, not
stringly-typed top-level errors).

All people, companies and salaries are **synthetic**. Tax rates are **illustrative flat rates**, not tax law.

```mermaid
flowchart LR
    ui[React + TS console<br/>urql · codegen types<br/>CSS modules + tokens] -->|POST /graphql| gql
    ui -->|POST /auth/login<br/>GET /payroll-runs/:id/payslips.csv| rest

    subgraph api [FastAPI]
        gql[Strawberry schema<br/>depth · alias · cost limits] --> perm{permissions<br/>row + field level}
        perm --> res[resolvers]
        res --> dl[DataLoaders<br/>one query per field per request]
        res --> svc[services<br/>Pydantic input validation<br/>hire · leave · payroll rules]
        rest[REST routes<br/>login · health · CSV]
    end

    dl & svc & rest --> pg[(PostgreSQL<br/>Alembic migration<br/>CHECK + UNIQUE constraints)]
```

## Quickstart

Needs [uv](https://docs.astral.sh/uv/), Node 24 and a local PostgreSQL 16 (or Docker).

```bash
# Everything in Docker: Postgres, API (migrated + seeded), nginx-served UI
docker compose up --build          # -> http://localhost:8080

# Or locally
make install                       # uv sync + npm ci
make db                            # createdb borderless + borderless_test, migrate, seed synthetic data
make dev-api                       # FastAPI on :8000 (GraphiQL at /graphql)
make dev-web                       # Vite on :5173, proxies the API

make test                          # ruff + 52 pytest tests, then codegen + tsc + oxlint + 15 Vitest tests
make e2e                           # Playwright smoke + axe accessibility scans against the real stack
make bench                         # DataLoader on vs off -> reports/bench.json (re-seeds $DATABASE_URL)
```

Demo sign-ins (password `demo-password`): `admin@acme.example` (company admin), `employee1@acme.example`
(employee). `admin@globex.example` is a second company used to test isolation.

## What's in it

| Area | Details |
|---|---|
| Domain | Countries (currency, illustrative employer/income tax rates, annual leave days), companies, employees, contracts (country, currency, annual salary, start/end), payroll runs per company + country + month with one payslip per active employee (gross, employer tax, income tax, net), leave requests with a pending → approved/rejected workflow. |
| Queries | `me`, `countries`, `employees(first, after, filter)`, `employee(id)`, `leaveRequests(status, first, after)`, `payrollRuns(first, after, countryCode)`, `payrollRun(id)`. Connections are cursor-paginated with `totalCount` (only counted when asked). |
| Mutations | `hireEmployee`, `submitLeaveRequest`, `decideLeaveRequest`, `runPayroll`. Each returns a union: `…Success \| ValidationError \| NotAllowedError`. |
| REST | `POST /auth/login` (JWT), `GET /health` (checks the DB), `GET /payroll-runs/{id}/payslips.csv` (admin of the run's company only). |
| UI | Directory with search + country filter and "load more" pagination; employee page with contracts, payslips and leave; leave request form and an approval queue with status tabs; payroll runs with a run form, a run summary (totals, employer cost) and CSV export. Light and dark mode, phone to desktop. |

## How it works

| Concern | Code | What it does |
|---|---|---|
| Schema | `backend/src/borderless/api/schema.py` | Code-first Strawberry types built from ORM rows. The SDL is exported to `backend/schema.graphql`; a test fails if the committed SDL drifts from the code, and CI fails if the front end's generated types drift from the SDL. |
| N+1 | `api/loaders.py` | One `DataLoader` per relation (country, contracts, payslips with their run, leave, run totals, employee). Every batch is a single `WHERE … IN (…)` query. Each batch opens its own short session, because Strawberry resolves sibling fields concurrently and one `AsyncSession` must not be shared by two coroutines. `BORDERLESS_BATCHING=0` turns batching and caching off to reproduce the N+1 baseline for the benchmark. |
| Pagination | `api/pagination.py` | Keyset, not OFFSET: the cursor is the base64 of the last row's sort key (`(full_name, id)` for the directory), so page 10 costs the same as page 1 and inserts don't shift pages. `first` is capped at 100; bad cursors and page sizes are rejected with a clear error. |
| Permissions | `api/schema.py`, `auth.py` | **Row level:** every query is scoped to the viewer's company; another company's employee or payroll run reads as `null`, the same as a missing row, so IDs can't be probed. Employees list only their own leave. **Field level:** `contracts`, `currentContract`, `payslips` and `leaveRequests` on `Employee` are visible to the company admin or that employee; anyone else gets `null` plus a permission error on that path while the public directory card still resolves. Payroll queries and mutations are admin only. |
| Abuse limits | `api/limits.py` | Depth ≤ 8 and ≤ 15 aliases (Strawberry extensions), plus a static **cost** rule: each field costs 1, and a field with `first: N` multiplies the cost of its children by N. Validation runs before variables are known, so `first: $n` is costed at the cap (100). Queries over 5,000 are rejected before any resolver runs. |
| Validation and errors | `services.py`, `schema.py` | Inputs go through Pydantic (email shape, ISO country code, salary > 0, date order). Business rules raise a `DomainError(field, message)`: unknown country, duplicate email, leave in the past, weekend-only ranges, over 30 working days, overlapping requests, annual allowance exceeded, deciding a non-pending request, running a month twice. Mutations map both to `ValidationError { fieldErrors { field message } }` with camelCase field names the form can attach to inputs. The database backs the important ones with `CHECK` and `UNIQUE` constraints; a lost race on a unique constraint comes back as a typed error too. |
| Payroll | `rules.py`, `services.run_payroll` | Pure functions, unit-tested: monthly gross = annual / 12, taxes rounded half-up to cents, net = gross − income tax, employer cost = gross + employer tax. A run takes the latest contract active in the month for each employee, so a mid-history raise pays the old salary before and the new one after. |
| Auth | `auth.py`, `main.py` | scrypt password hashes (stdlib), HS256 JWT with role, company and employee claims, 8 h expiry. A tampered or expired token is treated as anonymous. |
| Front end | `frontend/src` | urql with `graphql()` documents compiled by graphql-codegen's client preset, so every query result and variable is typed from the server schema. CSS is plain CSS modules over custom-property design tokens (`index.css`): grid and flex layouts, `auto-fill`/`minmax` card grids, breakpoints from 24 to 52 rem, `color-mix`, `:has()`/`:focus-within` focus rings on whole-card links, a skip link, `prefers-color-scheme` dark mode and `prefers-reduced-motion`. Wide tables scroll inside a labelled, focusable region instead of the page. |

## Measured results

Measured on an Apple-silicon Mac (macOS, Python 3.12, PostgreSQL 16 on localhost) on 2026-12-02. Sources:
`reports/bench.json` (from `make bench`), the pytest, Vitest and Playwright output.

**Nested directory query, DataLoader batching on vs off** (`make bench`)

The query asks for a page of employees with, per employee, the country, current contract, all contracts, all
payslips and all leave requests. Seed: 240 + 30 synthetic employees, 3 payroll months (810 payslips). Each
configuration ran 200 timed requests after 20 warm-up requests, in-process (httpx ASGI transport → FastAPI →
Strawberry → asyncpg → local Postgres), so latency includes the full GraphQL stack but not the network.

| Page size | SQL statements per request (off → on) | p50 latency (off → on) | p95 latency (off → on) |
|---|---|---|---|
| 25 | 126 → **5** | 54.8 → 7.4 ms | 80.4 → 32.7 ms |
| 50 | 251 → **5** | 93.0 → 11.1 ms | 122.0 → 38.0 ms |
| 100 | 501 → **5** | 180.8 → 18.2 ms | 199.8 → 47.4 ms |

Without batching the count is 1 + 5 per employee (country, contracts twice, payslips, leave). With batching it is
1 page query + 4 batch queries at every page size. `tests/test_dataloader.py` asserts exactly that (5 at page sizes 10
and 40 with batching, 1 + 5n without), so an N+1 regression fails CI. With batching on, p95 is 3–4× p50; I have not
profiled that tail.

**Tests**

| Suite | Count | What |
|---|---|---|
| pytest | **52** | 11 pure rule tests (payslip rounding, business days, contract/period overlap); 12 service tests and 25 API tests against real Postgres, with the schema built by the Alembic migration: pagination walks every row once in order, filters and LIKE escaping, typed mutation errors, the leave workflow, row- and field-level permissions, CSV authorisation, tampered tokens, depth/alias/cost limits, and the DataLoader statement counts; 3 REST tests; 1 SDL drift check |
| Vitest + Testing Library | **15** | Directory pagination and filters, leave form local and server validation (with `aria-invalid` and `aria-describedby`), approval queue, payroll form and run summary, private-field handling, sign-in errors |
| Playwright | **3** | Sign-in, admin journey (directory → filter → employee → payroll run → CSV download), and a two-user leave request → approval flow against the real API and database |

**Accessibility:** the Playwright suite runs axe-core (WCAG 2.0/2.1 A and AA rules) on 7 screens in both light and
dark mode, 14 scans. The first run found 2 colour-contrast failures (light-mode "approved" and "pending" badges at
4.06:1 and 4.34:1). After darkening those two tokens, all 14 scans report **0 violations**. I did not run Lighthouse.

## Design decisions

- **Why GraphQL here.** The screens want different shapes of the same graph: the directory needs a name and a
  country per person, the employee page needs contracts, payslips and leave for one person, and the payroll page needs
  per-run totals. One typed endpoint with client-chosen fields fits that better than a REST endpoint per screen, and
  codegen gives the UI compile-time types for every result.
- **Why some REST anyway.** Login, health checks and a CSV download are plain resources. A file export over GraphQL
  would mean base64 in JSON. Both styles share the same auth and the same company scoping.
- **Errors as data.** Expected failures (validation, business rules, permissions on a mutation) are union members
  the client must handle, and the generated TypeScript types force a `__typename` check. Top-level `errors` are kept
  for the unexpected and for field-level permission denials on queries.
- **Hide, don't refuse, across tenants.** Another company's records read as `null` with no error, so a client can't
  tell "exists but forbidden" from "doesn't exist".
- **Keyset pagination.** Stable under inserts, constant cost per page, and the composite index
  `(company_id, full_name, id)` serves both the filter and the sort.

## Limitations

- **Synthetic data and illustrative rates.** Every person and company is generated. Each country has one flat
  employer rate and one flat income-tax rate; real payroll has brackets, caps, social-security ceilings, allowances
  and filing rules. Nothing here is tax or legal advice.
- **Payroll is simplified.** No proration for mid-month starts or leavers, no unpaid-leave deductions, no
  multi-currency reporting (each run is in its country's currency), and every currency uses two decimal places
  (JPY has none in practice).
- **Leave** counts weekdays only; there are no public-holiday calendars, half days or carry-over.
- **Auth is a demo.** Users are seeded, there is no sign-up, refresh token, revocation or rate limiting on login, and
  the JWT lives in `localStorage` (an httpOnly cookie would be safer against XSS). Set `JWT_SECRET` outside local use.
- **Cost limit is static.** Un-paginated child lists (an employee's payslips) count once, not by their real length,
  and `first: $var` is always costed at the cap. A production limit would also track runtime cost.
- **Benchmark scope.** One machine, in-process client, a small seed and a single concurrent client. It shows the
  shape of the N+1 problem, not production throughput.
- `docker compose up` re-seeds the demo data on every API start.

## Layout

```
backend/
  src/borderless/   models.py, rules.py (pure payroll/leave maths), services.py, auth.py, seed.py, main.py (REST)
    api/            schema.py, loaders.py, pagination.py, limits.py
  alembic/          migration 0001
  tests/            pytest: rules, services, graphql, permissions, limits, dataloader, rest, schema
  scripts/bench.py  DataLoader on/off benchmark
  schema.graphql    exported SDL (input to frontend codegen)
frontend/
  src/pages/        Directory, EmployeeDetail, Leave, Payroll, PayrollRunDetail, Login (+ *.module.css, *.test.tsx)
  src/gql/          generated by graphql-codegen
  e2e/              Playwright + axe
reports/bench.json
```

## License

MIT
