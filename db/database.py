"""Camada de banco (PostgreSQL obrigatorio)."""

from __future__ import annotations

import threading
import re
from typing import Any

import config
from db.sql_placeholder import convert_qmark_to_named
from utils.logger import get_logger

try:
    from sqlalchemy import create_engine, text
except ImportError:
    create_engine = None
    text = None

logger = get_logger(__name__)

# Estado global
_db_engine = None
_db_lock = threading.Lock()
_db_backend: str | None = None
_pg_pk_cache: dict[str, tuple[str, ...]] = {}


def _is_postgres_url(url: str) -> bool:
    normalized = str(url or "").strip().lower()
    return normalized.startswith("postgres://") or normalized.startswith("postgresql://")


def _init_postgres_engine(url: str):
    if create_engine is None or text is None:
        raise RuntimeError(
            "SQLAlchemy nao instalado para backend PostgreSQL. "
            "Instale as dependencias e tente novamente."
        )
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=max(1, int(getattr(config, "DB_POOL_SIZE", 10) or 10)),
        max_overflow=max(0, int(getattr(config, "DB_MAX_OVERFLOW", 20) or 20)),
        pool_timeout=max(1, int(getattr(config, "DB_POOL_TIMEOUT_SECONDS", 30) or 30)),
        pool_recycle=max(60, int(getattr(config, "DB_POOL_RECYCLE_SECONDS", 1800) or 1800)),
        future=True,
    )


def _get_db() -> tuple[str, Any]:
    """Retorna o backend ativo e o engine correspondente."""
    global _db_engine, _db_backend
    if _db_backend is not None:
        return _db_backend, _db_engine

    database_url = str(getattr(config, "DATABASE_URL", "") or "").strip()
    if not _is_postgres_url(database_url):
        raise RuntimeError(
            "DATABASE_URL obrigatorio e deve ser PostgreSQL "
            "(postgresql://... ou postgres://...)."
        )
    _db_engine = _init_postgres_engine(database_url)
    _db_backend = "postgres"
    logger.info("Database backend ativo: postgres")
    return _db_backend, _db_engine


def current_backend() -> str:
    """Retorna o backend ativo (`postgres`)."""
    backend, _ = _get_db()
    return backend


def _execute_postgres(query: str, params: tuple[Any, ...]) -> None:
    assert _db_engine is not None
    rewritten = _rewrite_sqlite_compat_for_postgres(str(query or ""))
    rewritten = _rewrite_insert_or_replace_for_postgres(rewritten)
    sql, bind_params = convert_qmark_to_named(rewritten, params)
    with _db_engine.begin() as conn:
        conn.execute(text(sql), bind_params)


def _fetchone_postgres(query: str, params: tuple[Any, ...]) -> tuple[Any, ...] | None:
    assert _db_engine is not None
    rewritten = _rewrite_sqlite_compat_for_postgres(str(query or ""))
    sql, bind_params = convert_qmark_to_named(rewritten, params)
    is_write = bool(re.match(r"^\s*(INSERT|UPDATE|DELETE)\b", sql, flags=re.IGNORECASE))
    if is_write:
        # IMPORTANTE: queries de escrita com RETURNING precisam de commit.
        with _db_engine.begin() as conn:
            result = conn.execute(text(sql), bind_params)
            row = result.fetchone()
    else:
        with _db_engine.connect() as conn:
            result = conn.execute(text(sql), bind_params)
            row = result.fetchone()
    return tuple(row) if row is not None else None


def _fetchall_postgres(query: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    assert _db_engine is not None
    rewritten = _rewrite_sqlite_compat_for_postgres(str(query or ""))
    sql, bind_params = convert_qmark_to_named(rewritten, params)
    is_write = bool(re.match(r"^\s*(INSERT|UPDATE|DELETE)\b", sql, flags=re.IGNORECASE))
    if is_write:
        with _db_engine.begin() as conn:
            result = conn.execute(text(sql), bind_params)
            rows = result.fetchall()
    else:
        with _db_engine.connect() as conn:
            result = conn.execute(text(sql), bind_params)
            rows = result.fetchall()
    return [tuple(row) for row in rows]


def _rewrite_sqlite_compat_for_postgres(query: str) -> str:
    sql = str(query or "")
    if not sql:
        return sql

    # Discord IDs (snowflakes) excedem INTEGER em PostgreSQL.
    sql = re.sub(
        r"\b([a-zA-Z_][\w]*_id)\s+INTEGER\b",
        r"\1 BIGINT",
        sql,
        flags=re.IGNORECASE,
    )

    sql = re.sub(
        r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b",
        "BIGSERIAL PRIMARY KEY",
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(
        r"\bAUTOINCREMENT\b",
        "",
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(
        r"\bINSERT\s+OR\s+IGNORE\s+INTO\b",
        "INSERT INTO",
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(
        r"\s+COLLATE\s+NOCASE\b",
        "",
        sql,
        flags=re.IGNORECASE,
    )
    if re.search(r"\bINSERT\s+INTO\b", sql, flags=re.IGNORECASE) and "ON CONFLICT" not in sql.upper():
        if re.search(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", query, flags=re.IGNORECASE):
            sql = f"{sql.strip()} ON CONFLICT DO NOTHING"
    return sql


def _get_postgres_pk_columns(table_name: str) -> tuple[str, ...]:
    table = str(table_name or "").strip()
    if not table:
        return ()
    cached = _pg_pk_cache.get(table)
    if cached is not None:
        return cached
    assert _db_engine is not None
    sql = """
    SELECT a.attname
    FROM pg_index i
    JOIN pg_attribute a
      ON a.attrelid = i.indrelid
     AND a.attnum = ANY(i.indkey)
    WHERE i.indrelid = to_regclass(:table_name)
      AND i.indisprimary
    ORDER BY array_position(i.indkey, a.attnum)
    """
    with _db_engine.connect() as conn:
        rows = conn.execute(text(sql), {"table_name": table}).fetchall()
    cols = tuple(str(r[0]) for r in rows if r and r[0])
    _pg_pk_cache[table] = cols
    return cols


def _rewrite_insert_or_replace_for_postgres(query: str) -> str:
    sql = str(query or "")
    if not re.search(r"\bINSERT\s+OR\s+REPLACE\s+INTO\b", sql, flags=re.IGNORECASE):
        return sql

    pattern = re.compile(
        r"INSERT\s+OR\s+REPLACE\s+INTO\s+([a-zA-Z_][\w]*)\s*\(([^)]*)\)\s*VALUES\s*\(([^)]*)\)",
        flags=re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(sql)
    if not match:
        logger.warning("Query INSERT OR REPLACE nao reconhecida para rewrite postgres; usando fallback.")
        return re.sub(r"\bINSERT\s+OR\s+REPLACE\s+INTO\b", "INSERT INTO", sql, flags=re.IGNORECASE)

    table = match.group(1).strip()
    columns = [c.strip() for c in match.group(2).split(",") if c.strip()]
    values_sql = match.group(3).strip()
    pk_cols = [c for c in _get_postgres_pk_columns(table) if c in columns]
    if not pk_cols:
        logger.warning("Tabela %s sem PK detectada para INSERT OR REPLACE; usando INSERT simples.", table)
        return re.sub(r"\bINSERT\s+OR\s+REPLACE\s+INTO\b", "INSERT INTO", sql, flags=re.IGNORECASE)

    update_cols = [c for c in columns if c not in pk_cols]
    conflict_target = ", ".join(pk_cols)
    if update_cols:
        set_clause = ", ".join(f"{col}=EXCLUDED.{col}" for col in update_cols)
        upsert_tail = f" ON CONFLICT ({conflict_target}) DO UPDATE SET {set_clause}"
    else:
        upsert_tail = f" ON CONFLICT ({conflict_target}) DO NOTHING"

    rebuilt = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({values_sql}){upsert_tail}"
    return pattern.sub(rebuilt, sql, count=1)


def execute(query: str, params: tuple[Any, ...] = ()) -> None:
    """Executa query sem retorno (INSERT/UPDATE/DELETE/DDL)."""
    _get_db()
    with _db_lock:
        try:
            _execute_postgres(query, params)
            return
        except Exception as exc:
            logger.error("Erro ao executar query (postgres): %s\nQuery: %s", exc, query)
            raise


def fetchone(query: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
    """Executa query e retorna uma unica linha."""
    _get_db()
    with _db_lock:
        try:
            return _fetchone_postgres(query, params)
        except Exception as exc:
            logger.error("Erro ao buscar linha (postgres): %s\nQuery: %s", exc, query)
            raise


def fetchall(query: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """Executa query e retorna todas as linhas."""
    _get_db()
    with _db_lock:
        try:
            return _fetchall_postgres(query, params)
        except Exception as exc:
            logger.error("Erro ao buscar linhas (postgres): %s\nQuery: %s", exc, query)
            raise


def close() -> None:
    """Fecha conexao/engine ativo."""
    global _db_engine, _db_backend
    with _db_lock:
        if _db_engine is not None:
            try:
                _db_engine.dispose()
            finally:
                _db_engine = None
        _db_backend = None
