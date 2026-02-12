"""Helpers de evolucao de schema compativeis com SQLite/PostgreSQL."""

from __future__ import annotations

from db import database


def _extract_column_name(column_definition: str) -> str:
    definition = str(column_definition or "").strip()
    if not definition:
        raise ValueError("column_definition vazio.")
    return definition.split()[0].strip()


def get_existing_columns(table_name: str) -> set[str]:
    table = str(table_name or "").strip()
    if not table:
        return set()
    backend = database.current_backend()
    if backend == "postgres":
        rows = database.fetchall(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = ?
            """,
            (table,),
        )
        return {str(row[0]) for row in rows if row and row[0]}
    rows = database.fetchall(f"PRAGMA table_info({table})")
    return {str(row[1]) for row in rows if row and len(row) > 1 and row[1]}


def ensure_column(table_name: str, column_definition: str) -> None:
    table = str(table_name or "").strip()
    if not table:
        raise ValueError("table_name vazio.")
    col_name = _extract_column_name(column_definition)
    existing = get_existing_columns(table)
    if col_name in existing:
        return
    database.execute(f"ALTER TABLE {table} ADD COLUMN {column_definition}")


def ensure_index(index_name: str, table_name: str, expression_sql: str) -> None:
    idx = str(index_name or "").strip()
    table = str(table_name or "").strip()
    expr = str(expression_sql or "").strip()
    if not idx or not table or not expr:
        raise ValueError("Parametros invalidos em ensure_index.")
    database.execute(f"CREATE INDEX IF NOT EXISTS {idx} ON {table} ({expr})")
