"""Repositorio de tenancy (mapeamento dono da licenca <-> guild)."""

from __future__ import annotations

import asyncio
import time
import threading

from db import database
from db.schema_helpers import ensure_index


_tenancy_ready = False
_tenancy_lock = threading.Lock()


def init_tenancy_tables() -> None:
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS tenant_guild_owners (
            guild_id INTEGER PRIMARY KEY,
            tenant_owner_id INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL
        )
        """
    )
    ensure_index(
        "idx_tenant_guild_owners_owner",
        "tenant_guild_owners",
        "tenant_owner_id",
    )
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS tenant_staff_access (
            guild_id INTEGER NOT NULL,
            discord_user_id INTEGER NOT NULL,
            updated_at REAL NOT NULL,
            PRIMARY KEY (guild_id, discord_user_id)
        )
        """
    )
    ensure_index(
        "idx_tenant_staff_access_guild",
        "tenant_staff_access",
        "guild_id",
    )


def _ensure_tenancy_tables() -> None:
    global _tenancy_ready
    if _tenancy_ready:
        return
    with _tenancy_lock:
        if _tenancy_ready:
            return
        init_tenancy_tables()
        _tenancy_ready = True


def _set_tenant_owner(guild_id: int, tenant_owner_id: int) -> None:
    _ensure_tenancy_tables()
    database.execute(
        """
        INSERT INTO tenant_guild_owners (guild_id, tenant_owner_id, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id) DO UPDATE SET
            tenant_owner_id = excluded.tenant_owner_id,
            updated_at = excluded.updated_at
        """,
        (int(guild_id), int(tenant_owner_id or 0), float(time.time())),
    )


async def set_tenant_owner(guild_id: int, tenant_owner_id: int) -> None:
    await asyncio.to_thread(_set_tenant_owner, guild_id, tenant_owner_id)


def set_tenant_owner_sync(guild_id: int, tenant_owner_id: int) -> None:
    _set_tenant_owner(guild_id, tenant_owner_id)


def _get_tenant_owner(guild_id: int) -> int:
    _ensure_tenancy_tables()
    row = database.fetchone(
        "SELECT tenant_owner_id FROM tenant_guild_owners WHERE guild_id = ?",
        (int(guild_id),),
    )
    if not row:
        return 0
    return int(row[0] or 0)


async def get_tenant_owner(guild_id: int) -> int:
    return await asyncio.to_thread(_get_tenant_owner, guild_id)


def get_tenant_owner_sync(guild_id: int) -> int:
    return _get_tenant_owner(guild_id)


def _list_tenant_guild_ids(tenant_owner_id: int) -> list[int]:
    _ensure_tenancy_tables()
    rows = database.fetchall(
        "SELECT guild_id FROM tenant_guild_owners WHERE tenant_owner_id = ? ORDER BY guild_id ASC",
        (int(tenant_owner_id or 0),),
    )
    return [int(row[0]) for row in rows if row and row[0]]


async def list_tenant_guild_ids(tenant_owner_id: int) -> list[int]:
    return await asyncio.to_thread(_list_tenant_guild_ids, tenant_owner_id)


def list_tenant_guild_ids_sync(tenant_owner_id: int) -> list[int]:
    return _list_tenant_guild_ids(tenant_owner_id)


def _list_tenant_staff_ids(guild_id: int) -> list[int]:
    _ensure_tenancy_tables()
    rows = database.fetchall(
        "SELECT DISTINCT discord_user_id FROM tenant_staff_access WHERE guild_id = ? ORDER BY discord_user_id ASC",
        (int(guild_id),),
    )
    return [int(row[0]) for row in rows if row and row[0]]


def list_tenant_staff_ids_sync(guild_id: int) -> list[int]:
    return _list_tenant_staff_ids(guild_id)


async def list_tenant_staff_ids(guild_id: int) -> list[int]:
    return await asyncio.to_thread(_list_tenant_staff_ids, guild_id)


def _is_tenant_staff(guild_id: int, discord_user_id: int) -> bool:
    _ensure_tenancy_tables()
    row = database.fetchone(
        """
        SELECT 1
        FROM tenant_staff_access
        WHERE guild_id = ? AND discord_user_id = ?
        LIMIT 1
        """,
        (int(guild_id), int(discord_user_id)),
    )
    return row is not None


def is_tenant_staff_sync(guild_id: int, discord_user_id: int) -> bool:
    return _is_tenant_staff(guild_id, discord_user_id)


async def is_tenant_staff(guild_id: int, discord_user_id: int) -> bool:
    return await asyncio.to_thread(_is_tenant_staff, guild_id, discord_user_id)


def _grant_tenant_staff(guild_id: int, discord_user_id: int) -> None:
    _ensure_tenancy_tables()
    database.execute(
        """
        INSERT INTO tenant_staff_access (guild_id, discord_user_id, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id, discord_user_id) DO UPDATE SET
            updated_at = excluded.updated_at
        """,
        (int(guild_id), int(discord_user_id), float(time.time())),
    )


def grant_tenant_staff_sync(guild_id: int, discord_user_id: int) -> None:
    _grant_tenant_staff(guild_id, discord_user_id)


async def grant_tenant_staff(guild_id: int, discord_user_id: int) -> None:
    await asyncio.to_thread(_grant_tenant_staff, guild_id, discord_user_id)


def _replace_tenant_staff(guild_id: int, discord_user_id: int) -> None:
    _ensure_tenancy_tables()
    guild_id_i = int(guild_id)
    user_id_i = int(discord_user_id)
    now = float(time.time())
    database.execute(
        "DELETE FROM tenant_staff_access WHERE guild_id = ? AND discord_user_id <> ?",
        (guild_id_i, user_id_i),
    )
    database.execute(
        """
        INSERT INTO tenant_staff_access (guild_id, discord_user_id, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id, discord_user_id) DO UPDATE SET
            updated_at = excluded.updated_at
        """,
        (guild_id_i, user_id_i, now),
    )


def replace_tenant_staff_sync(guild_id: int, discord_user_id: int) -> None:
    _replace_tenant_staff(guild_id, discord_user_id)


async def replace_tenant_staff(guild_id: int, discord_user_id: int) -> None:
    await asyncio.to_thread(_replace_tenant_staff, guild_id, discord_user_id)


def _revoke_tenant_staff(guild_id: int, discord_user_id: int) -> None:
    _ensure_tenancy_tables()
    database.execute(
        "DELETE FROM tenant_staff_access WHERE guild_id = ? AND discord_user_id = ?",
        (int(guild_id), int(discord_user_id)),
    )


def revoke_tenant_staff_sync(guild_id: int, discord_user_id: int) -> None:
    _revoke_tenant_staff(guild_id, discord_user_id)


async def revoke_tenant_staff(guild_id: int, discord_user_id: int) -> None:
    await asyncio.to_thread(_revoke_tenant_staff, guild_id, discord_user_id)
