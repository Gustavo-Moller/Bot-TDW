"""Versionamento simples de schema para migracoes incrementais."""

from __future__ import annotations

import time
from collections.abc import Callable

from db import database
from db.schema_helpers import ensure_column, ensure_index

MigrationFn = Callable[[], None]


def _init_schema_migrations_table() -> None:
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            id TEXT PRIMARY KEY,
            applied_at REAL NOT NULL
        )
        """
    )


def _is_applied(migration_id: str) -> bool:
    row = database.fetchone(
        "SELECT 1 FROM schema_migrations WHERE id = ? LIMIT 1",
        (str(migration_id),),
    )
    return row is not None


def _mark_applied(migration_id: str) -> None:
    database.execute(
        "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
        (str(migration_id), float(time.time())),
    )


def _migration_20260212_add_tenant_owner_columns() -> None:
    ensure_column("vip_members", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    ensure_column("vip_payments", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    ensure_column("custom_embeds", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    ensure_column("xp_totals", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")

    ensure_index(
        "idx_vip_members_tenant_guild_active",
        "vip_members",
        "tenant_owner_id, guild_id, active",
    )
    ensure_index(
        "idx_vip_payments_tenant_guild_status",
        "vip_payments",
        "tenant_owner_id, guild_id, status",
    )
    ensure_index(
        "idx_custom_embeds_tenant_guild",
        "custom_embeds",
        "tenant_owner_id, guild_id",
    )
    ensure_index(
        "idx_xp_totals_tenant_guild_user",
        "xp_totals",
        "tenant_owner_id, guild_id, user_id",
    )


def _migration_20260212_convert_discord_ids_to_bigint() -> None:
    if database.current_backend() != "postgres":
        return

    rows = database.fetchall(
        """
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND (
            column_name = 'guild_id'
            OR column_name = 'user_id'
            OR column_name = 'role_id'
            OR column_name = 'channel_id'
            OR column_name = 'category_id'
            OR column_name = 'message_id'
            OR column_name = 'author_id'
            OR column_name = 'owner_id'
            OR column_name = 'target_id'
            OR column_name = 'admin_id'
            OR column_name = 'tenant_owner_id'
            OR column_name = 'discord_user_id'
            OR column_name = 'vip_role_id'
            OR column_name = 'ticket_channel_id'
          )
          AND data_type = 'integer'
        ORDER BY table_name, column_name
        """
    )

    for table_name, column_name, _ in rows:
        table = str(table_name or "").strip()
        column = str(column_name or "").strip()
        if not table or not column:
            continue
        database.execute(
            f'ALTER TABLE "{table}" ALTER COLUMN "{column}" TYPE BIGINT'
        )


def _migration_20260213_add_member_growth_daily() -> None:
    from db.repositories import init_member_growth_table

    init_member_growth_table()


MIGRATIONS: list[tuple[str, MigrationFn]] = [
    ("20260212_add_tenant_owner_columns", _migration_20260212_add_tenant_owner_columns),
    ("20260212_convert_discord_ids_to_bigint", _migration_20260212_convert_discord_ids_to_bigint),
    ("20260213_add_member_growth_daily", _migration_20260213_add_member_growth_daily),
]


def apply_schema_migrations() -> None:
    _init_schema_migrations_table()
    for migration_id, fn in MIGRATIONS:
        if _is_applied(migration_id):
            continue
        fn()
        _mark_applied(migration_id)
