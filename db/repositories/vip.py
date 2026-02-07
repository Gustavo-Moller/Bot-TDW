"""
Repository for VIP member features.

Manages VIP calls, custom roles, and shawty assignments.
"""

import asyncio
import time

from db import database


# ============================================================================
# VIP Calls
# ============================================================================

def _get_vip_call(guild_id: int, owner_id: int):
    row = database.fetchone(
        "SELECT channel_id FROM vip_calls WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )
    if not row:
        return None
    return int(row[0])


async def get_vip_call(guild_id: int, owner_id: int):
    return await asyncio.to_thread(_get_vip_call, guild_id, owner_id)


def _upsert_vip_call(guild_id: int, owner_id: int, channel_id: int):
    database.execute(
        """
        INSERT INTO vip_calls (guild_id, owner_id, channel_id, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(guild_id, owner_id) DO UPDATE SET
            channel_id = excluded.channel_id
        """,
        (guild_id, owner_id, channel_id, time.time()),
    )


async def upsert_vip_call(guild_id: int, owner_id: int, channel_id: int):
    await asyncio.to_thread(_upsert_vip_call, guild_id, owner_id, channel_id)


def _clear_vip_call(guild_id: int, owner_id: int):
    database.execute(
        "DELETE FROM vip_calls WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )


async def clear_vip_call(guild_id: int, owner_id: int):
    await asyncio.to_thread(_clear_vip_call, guild_id, owner_id)


# ============================================================================
# VIP Custom Roles
# ============================================================================

def _get_vip_custom_role(guild_id: int, owner_id: int):
    row = database.fetchone(
        "SELECT role_id FROM vip_custom_roles WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )
    if not row:
        return None
    return int(row[0])


async def get_vip_custom_role(guild_id: int, owner_id: int):
    return await asyncio.to_thread(_get_vip_custom_role, guild_id, owner_id)


def _list_vip_custom_roles(guild_id: int):
    rows = database.fetchall(
        "SELECT owner_id, role_id FROM vip_custom_roles WHERE guild_id = ?",
        (guild_id,),
    )
    return [(int(row[0]), int(row[1])) for row in rows if row and row[0] and row[1]]


async def list_vip_custom_roles(guild_id: int):
    return await asyncio.to_thread(_list_vip_custom_roles, guild_id)


def _list_vip_custom_role_ids(guild_id: int):
    rows = database.fetchall(
        "SELECT role_id FROM vip_custom_roles WHERE guild_id = ?",
        (guild_id,),
    )
    return [int(row[0]) for row in rows if row and row[0]]


async def list_vip_custom_role_ids(guild_id: int):
    return await asyncio.to_thread(_list_vip_custom_role_ids, guild_id)


def _upsert_vip_custom_role(guild_id: int, owner_id: int, role_id: int):
    database.execute(
        """
        INSERT INTO vip_custom_roles (guild_id, owner_id, role_id, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(guild_id, owner_id) DO UPDATE SET
            role_id = excluded.role_id
        """,
        (guild_id, owner_id, role_id, time.time()),
    )


async def upsert_vip_custom_role(guild_id: int, owner_id: int, role_id: int):
    await asyncio.to_thread(_upsert_vip_custom_role, guild_id, owner_id, role_id)


def _clear_vip_custom_role(guild_id: int, owner_id: int):
    database.execute(
        "DELETE FROM vip_custom_roles WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )


async def clear_vip_custom_role(guild_id: int, owner_id: int):
    await asyncio.to_thread(_clear_vip_custom_role, guild_id, owner_id)


# ============================================================================
# VIP Shawty Assignments
# ============================================================================

def _list_shawty_targets(guild_id: int, owner_id: int):
    rows = database.fetchall(
        "SELECT target_id FROM vip_shawty_assignments WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )
    return [int(row[0]) for row in rows]


async def list_shawty_targets(guild_id: int, owner_id: int):
    return await asyncio.to_thread(_list_shawty_targets, guild_id, owner_id)


def _add_shawty_target(guild_id: int, owner_id: int, target_id: int):
    database.execute(
        """
        INSERT OR IGNORE INTO vip_shawty_assignments (guild_id, owner_id, target_id, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (guild_id, owner_id, target_id, time.time()),
    )


async def add_shawty_target(guild_id: int, owner_id: int, target_id: int):
    await asyncio.to_thread(_add_shawty_target, guild_id, owner_id, target_id)


def _remove_shawty_target(guild_id: int, owner_id: int, target_id: int):
    database.execute(
        "DELETE FROM vip_shawty_assignments WHERE guild_id = ? AND owner_id = ? AND target_id = ?",
        (guild_id, owner_id, target_id),
    )


async def remove_shawty_target(guild_id: int, owner_id: int, target_id: int):
    await asyncio.to_thread(_remove_shawty_target, guild_id, owner_id, target_id)


def _clear_shawty_targets(guild_id: int, owner_id: int):
    database.execute(
        "DELETE FROM vip_shawty_assignments WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )


async def clear_shawty_targets(guild_id: int, owner_id: int):
    await asyncio.to_thread(_clear_shawty_targets, guild_id, owner_id)


# ============================================================================
# VIP Members Registry (Panel + Sync)
# ============================================================================

def _upsert_vip_member(
    guild_id: int,
    user_id: int,
    vip_role_id: int,
    source: str = "automatico",
    expires_at: float | None = None,
):
    now = time.time()
    database.execute(
        """
        INSERT INTO vip_members (
            guild_id, user_id, vip_role_id, source, created_at, updated_at, expires_at, active
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            vip_role_id = excluded.vip_role_id,
            source = excluded.source,
            updated_at = excluded.updated_at,
            expires_at = excluded.expires_at,
            active = 1
        """,
        (
            int(guild_id),
            int(user_id),
            int(vip_role_id),
            str(source or "automatico"),
            float(now),
            float(now),
            expires_at,
        ),
    )


async def upsert_vip_member(
    guild_id: int,
    user_id: int,
    vip_role_id: int,
    source: str = "automatico",
    expires_at: float | None = None,
):
    await asyncio.to_thread(
        _upsert_vip_member,
        guild_id,
        user_id,
        vip_role_id,
        source,
        expires_at,
    )


def _deactivate_vip_member(guild_id: int, user_id: int, source: str = "automatico"):
    now = time.time()
    database.execute(
        """
        UPDATE vip_members
        SET active = 0,
            source = ?,
            updated_at = ?
        WHERE guild_id = ? AND user_id = ?
        """,
        (
            str(source or "automatico"),
            float(now),
            int(guild_id),
            int(user_id),
        ),
    )


async def deactivate_vip_member(guild_id: int, user_id: int, source: str = "automatico"):
    await asyncio.to_thread(_deactivate_vip_member, guild_id, user_id, source)


def _list_active_vip_member_user_ids(guild_id: int):
    rows = database.fetchall(
        "SELECT user_id FROM vip_members WHERE guild_id = ? AND active = 1",
        (int(guild_id),),
    )
    return [int(row[0]) for row in rows if row and row[0]]


async def list_active_vip_member_user_ids(guild_id: int):
    return await asyncio.to_thread(_list_active_vip_member_user_ids, guild_id)


def _count_vip_members(guild_id: int, q: str = "", status: str = "active") -> int:
    status_value = str(status or "active").strip().lower()
    where = ["guild_id = ?"]
    params: list = [int(guild_id)]
    if status_value == "active":
        where.append("active = 1")
    elif status_value == "inactive":
        where.append("active = 0")
    if q:
        where.append("(CAST(user_id AS TEXT) LIKE ? OR CAST(vip_role_id AS TEXT) LIKE ? OR source LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like])
    row = database.fetchone(
        f"SELECT COUNT(*) FROM vip_members WHERE {' AND '.join(where)}",
        tuple(params),
    )
    return int(row[0]) if row else 0


async def count_vip_members(guild_id: int, q: str = "", status: str = "active") -> int:
    return await asyncio.to_thread(_count_vip_members, guild_id, q, status)


def _list_vip_members(
    guild_id: int,
    q: str = "",
    status: str = "active",
    limit: int = 20,
    offset: int = 0,
):
    status_value = str(status or "active").strip().lower()
    where = ["guild_id = ?"]
    params: list = [int(guild_id)]
    if status_value == "active":
        where.append("active = 1")
    elif status_value == "inactive":
        where.append("active = 0")
    if q:
        where.append("(CAST(user_id AS TEXT) LIKE ? OR CAST(vip_role_id AS TEXT) LIKE ? OR source LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like])
    params.extend([max(1, int(limit)), max(0, int(offset))])
    rows = database.fetchall(
        f"""
        SELECT guild_id, user_id, vip_role_id, source, created_at, updated_at, expires_at, active
        FROM vip_members
        WHERE {' AND '.join(where)}
        ORDER BY active DESC, updated_at DESC
        LIMIT ? OFFSET ?
        """,
        tuple(params),
    )
    result = []
    for row in rows:
        result.append(
            {
                "guild_id": int(row[0]),
                "user_id": int(row[1]),
                "vip_role_id": int(row[2]),
                "source": str(row[3] or ""),
                "created_at": float(row[4] or 0.0),
                "updated_at": float(row[5] or 0.0),
                "expires_at": float(row[6]) if row[6] is not None else None,
                "active": bool(int(row[7] or 0)),
            }
        )
    return result


async def list_vip_members(
    guild_id: int,
    q: str = "",
    status: str = "active",
    limit: int = 20,
    offset: int = 0,
):
    return await asyncio.to_thread(_list_vip_members, guild_id, q, status, limit, offset)
