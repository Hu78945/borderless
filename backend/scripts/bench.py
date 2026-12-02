"""Benchmark the nested directory query with and without DataLoader batching.

Seeds the full synthetic set (240 + 30 employees, 3 payroll months) into $DATABASE_URL, then for each page size
sends the same GraphQL request N times in-process (httpx ASGI transport -> FastAPI -> Strawberry -> asyncpg ->
local Postgres) and records SQL statements per request and latency percentiles. Writes ../reports/bench.json."""

import asyncio
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import httpx

from borderless.config import Settings
from borderless.db import make_sessionmaker
from borderless.main import create_app
from borderless.seed import DEMO_PASSWORD, reset, seed

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.conftest import QueryCounter  # noqa: E402
from tests.test_dataloader import NESTED  # noqa: E402

N = int(os.environ.get("BENCH_N", "200"))
WARMUP = 20
PAGES = (25, 50, 100)


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p / 100 * (len(xs) - 1)))]


async def run(batching: bool, page: int) -> dict:
    app = create_app(Settings(database_url=os.environ.get("DATABASE_URL", Settings.database_url), batching=batching))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://bench") as c:
        tok = (await c.post("/auth/login", json={"email": "admin@acme.example", "password": DEMO_PASSWORD})).json()
        headers = {"authorization": f"Bearer {tok['access_token']}"}
        body = {"query": NESTED, "variables": {"n": page}}
        with QueryCounter(app.state.engine) as qc:
            r = await c.post("/graphql", json=body, headers=headers)
        assert "errors" not in r.json(), r.text
        rows = len(r.json()["data"]["employees"]["edges"])
        for _ in range(WARMUP):
            await c.post("/graphql", json=body, headers=headers)
        times = []
        for _ in range(N):
            t0 = time.perf_counter()
            r = await c.post("/graphql", json=body, headers=headers)
            times.append((time.perf_counter() - t0) * 1000)
            r.raise_for_status()
    await app.state.engine.dispose()
    return {
        "batching": batching,
        "page_size": page,
        "employees_returned": rows,
        "sql_statements_per_request": qc.n,
        "requests": N,
        "p50_ms": round(pct(times, 50), 1),
        "p95_ms": round(pct(times, 95), 1),
        "mean_ms": round(statistics.fmean(times), 1),
    }


async def main():
    settings = Settings.from_env()
    app = create_app(settings)
    async with make_sessionmaker(app.state.engine)() as s:
        await reset(s)
        await seed(s)
    await app.state.engine.dispose()
    results = [await run(b, p) for p in PAGES for b in (False, True)]
    for r in results:
        print(json.dumps(r))
    out = Path(__file__).resolve().parents[2] / "reports" / "bench.json"
    out.parent.mkdir(exist_ok=True)
    meta = {
        "machine": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "seed": "240 + 30 synthetic employees, 3 payroll months",
    }
    out.write_text(json.dumps(meta | {"results": results}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
