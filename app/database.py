import os
from collections.abc import AsyncIterator
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine


def database_url() -> URL:
    password = os.getenv("MYSQL_PASSWORD")
    if not password:
        raise RuntimeError("MYSQL_PASSWORD is required")

    socket = os.getenv("MYSQL_UNIX_SOCKET", "").strip()
    query = {"charset": "utf8mb4"}
    if socket:
        query["unix_socket"] = socket

    return URL.create(
        "mysql+asyncmy",
        username=os.getenv("MYSQL_USER", "marketplace"),
        password=password,
        host=None if socket else os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=None if socket else int(os.getenv("MYSQL_PORT", "33307")),
        database=os.getenv("MYSQL_DATABASE", "marketplace"),
        query=query,
    )


@lru_cache
def database_engine() -> AsyncEngine:
    return create_async_engine(database_url(), pool_pre_ping=True, hide_parameters=True)


async def get_session() -> AsyncIterator[AsyncSession]:
    try:
        engine = database_engine()
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(503, "Database configuration is missing or invalid") from exc

    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
