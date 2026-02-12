"""Camada async para transicao SaaS (PostgreSQL + pool async).

Uso inicial: novos modulos podem consumir esta API sem depender da camada
sincrona legada.
"""

from __future__ import annotations

import asyncio
from typing import Any

import config
from db import database
from db.sql_placeholder import convert_qmark_to_named
from utils.logger import get_logger

try:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
except ImportError:  # pragma: no cover - opcional em runtime sqlite puro
    text = None
    AsyncEngine = None
    create_async_engine = None

logger = get_logger(__name__)

_async_engine: AsyncEngine | None = None
_lock = asyncio.Lock()


def _postgres_async_url(raw_url: str) -> str:
    url = str(raw_url or "").strip()
    if url.startswith("postgresql+asyncpg://"):
        return url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    return url


def _is_postgres_url(url: str) -> bool:
    normalized = str(url or "").strip().lower()
    return normalized.startswith("postgres://") or normalized.startswith("postgresql://")


async def _ensure_async_engine() -> AsyncEngine | None:
    global _async_engine
    if _async_engine is not None:
        return _async_engine
    database_url = str(getattr(config, "DATABASE_URL", "") or "").strip()
    if not _is_postgres_url(database_url):
        return None
    if not bool(getattr(config, "DB_ENABLE_POSTGRES_BETA", False)):
        return None
    if create_async_engine is None or text is None:
        raise RuntimeError(
            "Dependencias async de Postgres ausentes. Instale SQLAlchemy e asyncpg."
        )
    async with _lock:
        if _async_engine is None:
            _async_engine = create_async_engine(
                _postgres_async_url(database_url),
                pool_pre_ping=True,
                pool_size=max(1, int(getattr(config, "DB_POOL_SIZE", 10) or 10)),
                max_overflow=max(0, int(getattr(config, "DB_MAX_OVERFLOW", 20) or 20)),
                pool_timeout=max(1, int(getattr(config, "DB_POOL_TIMEOUT_SECONDS", 30) or 30)),
                pool_recycle=max(
                    60, int(getattr(config, "DB_POOL_RECYCLE_SECONDS", 1800) or 1800)
                ),
            )
            logger.info("Async database engine inicializado (postgres).")
    return _async_engine


async def execute(query: str, params: tuple[Any, ...] = ()) -> None:
    engine = await _ensure_async_engine()
    if engine is None:
        await asyncio.to_thread(database.execute, query, params)
        return
    sql, bind_params = convert_qmark_to_named(query, params)
    async with engine.begin() as conn:
        await conn.execute(text(sql), bind_params)


async def fetchone(query: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
    engine = await _ensure_async_engine()
    if engine is None:
        return await asyncio.to_thread(database.fetchone, query, params)
    sql, bind_params = convert_qmark_to_named(query, params)
    async with engine.connect() as conn:
        result = await conn.execute(text(sql), bind_params)
        row = result.fetchone()
    return tuple(row) if row is not None else None


async def fetchall(query: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    engine = await _ensure_async_engine()
    if engine is None:
        return await asyncio.to_thread(database.fetchall, query, params)
    sql, bind_params = convert_qmark_to_named(query, params)
    async with engine.connect() as conn:
        result = await conn.execute(text(sql), bind_params)
        rows = result.fetchall()
    return [tuple(row) for row in rows]


async def close() -> None:
    global _async_engine
    async with _lock:
        if _async_engine is not None:
            await _async_engine.dispose()
            _async_engine = None
