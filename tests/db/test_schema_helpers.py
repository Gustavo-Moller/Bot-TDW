from db import database
from db.schema_helpers import ensure_column, get_existing_columns


def test_ensure_column_adds_missing_column() -> None:
    table_name = "test_schema_helpers_cols"
    database.execute(f"DROP TABLE IF EXISTS {table_name}")
    database.execute(f"CREATE TABLE IF NOT EXISTS {table_name} (id INTEGER PRIMARY KEY)")

    ensure_column(table_name, "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    cols = get_existing_columns(table_name)

    assert "id" in cols
    assert "tenant_owner_id" in cols


def test_ensure_column_is_idempotent() -> None:
    table_name = "test_schema_helpers_idempotent"
    database.execute(f"DROP TABLE IF EXISTS {table_name}")
    database.execute(f"CREATE TABLE IF NOT EXISTS {table_name} (id INTEGER PRIMARY KEY)")

    ensure_column(table_name, "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    ensure_column(table_name, "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    cols = get_existing_columns(table_name)

    assert "tenant_owner_id" in cols
