import os
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from sqlalchemy import event

from alembic import command
from borderless.config import Settings
from borderless.db import make_sessionmaker
from borderless.main import create_app
from borderless.seed import DEMO_PASSWORD, reset, seed

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://localhost:5432/borderless_test")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    """Real Postgres, schema built by the Alembic migrations (so the migrations are tested too)."""
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes.update(url=TEST_DB, configure_logger=False)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def make_app(**settings):
    # The app's own bounded pool (10 + 20 overflow), as in production. With NullPool the un-batched N+1 test
    # opens one connection per concurrent resolver (200 at page size 40) and exceeds Postgres' default 100.
    return create_app(Settings(database_url=TEST_DB, **settings))


async def seeded(app, sizes=(12, 5)):
    async with make_sessionmaker(app.state.engine)() as s:
        await reset(s)
        await seed(s, sizes=sizes, months=2)


@pytest.fixture
async def app():
    app = make_app()
    await seeded(app)
    yield app
    await app.state.engine.dispose()


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def session(app):
    return make_sessionmaker(app.state.engine)


async def token(client, email: str) -> str:
    r = await client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


async def gql(client, query: str, variables: dict | None = None, *, as_: str | None = None) -> dict:
    headers = {"authorization": f"Bearer {await token(client, as_)}"} if as_ else {}
    r = await client.post("/graphql", json={"query": query, "variables": variables or {}}, headers=headers)
    return r.json()


class QueryCounter:
    """Counts SQL statements sent to Postgres through an engine."""

    def __init__(self, engine):
        self.n = 0
        self._engine = engine.sync_engine

    def _inc(self, *_):
        self.n += 1

    def __enter__(self):
        event.listen(self._engine, "before_cursor_execute", self._inc)
        return self

    def __exit__(self, *_):
        event.remove(self._engine, "before_cursor_execute", self._inc)


ADMIN = "admin@acme.example"
OTHER_ADMIN = "admin@globex.example"
EMP1 = "employee1@acme.example"
EMP2 = "employee2@acme.example"
