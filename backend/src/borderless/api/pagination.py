"""Keyset (cursor) pagination. The cursor is the opaque base64 of the sort-key values of the last row, so a
page is a single indexed range scan however deep the client pages (no OFFSET)."""

import base64
import json
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Generic, TypeVar

import strawberry
from graphql import GraphQLError
from sqlalchemy import Select, func, select, tuple_

T = TypeVar("T")


@strawberry.type
class PageInfo:
    has_next_page: bool
    end_cursor: str | None


@strawberry.type
class Edge(Generic[T]):
    cursor: str
    node: T


@strawberry.type
class Connection(Generic[T]):
    edges: list[Edge[T]]
    page_info: PageInfo
    count_fn: strawberry.Private[Callable[[], Awaitable[int]]]

    @strawberry.field(description="Total rows matching the filter (one extra COUNT query, only when asked).")
    async def total_count(self) -> int:
        return await self.count_fn()


def _encode(values: list) -> str:
    raw = json.dumps([v.isoformat() if isinstance(v, date) else v for v in values])
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode(cursor: str, keys) -> list:
    try:
        values = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        assert isinstance(values, list) and len(values) == len(keys)
        return [date.fromisoformat(v) if k.type.python_type is date else v for v, k in zip(values, keys, strict=True)]
    except Exception as e:
        raise GraphQLError("Invalid cursor.") from e


async def paginate(
    sessionmaker,
    stmt: Select,
    keys: list,
    *,
    first: int,
    after: str | None,
    max_page: int,
    to_node: Callable,
    desc: bool = False,
) -> Connection:
    if not 1 <= first <= max_page:
        raise GraphQLError(f"`first` must be between 1 and {max_page}.")
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    if after:
        vals = _decode(after, keys)
        stmt = stmt.where(tuple_(*keys) < tuple_(*vals) if desc else tuple_(*keys) > tuple_(*vals))
    stmt = stmt.order_by(*(k.desc() if desc else k.asc() for k in keys)).limit(first + 1)
    async with sessionmaker() as s:
        rows = (await s.scalars(stmt)).all()
    has_next, rows = len(rows) > first, rows[:first]
    edges = [Edge(cursor=_encode([getattr(r, k.key) for k in keys]), node=to_node(r)) for r in rows]

    async def count() -> int:
        async with sessionmaker() as s:
            return await s.scalar(count_stmt)

    return Connection(
        edges=edges,
        page_info=PageInfo(has_next_page=has_next, end_cursor=edges[-1].cursor if edges else None),
        count_fn=count,
    )
