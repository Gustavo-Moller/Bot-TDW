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

VIP_DEFAULT_DURATION_SECONDS = 30 * 24 * 60 * 60


def _normalize_expiry(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _serialize_vip_member_row(row):
    if not row:
        return None
    return {
        "guild_id": int(row[0]),
        "user_id": int(row[1]),
        "vip_role_id": int(row[2]),
        "source": str(row[3] or ""),
        "created_at": float(row[4] or 0.0),
        "updated_at": float(row[5] or 0.0),
        "expires_at": float(row[6]) if row[6] is not None else None,
        "active": bool(int(row[7] or 0)),
    }


def _get_vip_member(guild_id: int, user_id: int):
    row = database.fetchone(
        """
        SELECT guild_id, user_id, vip_role_id, source, created_at, updated_at, expires_at, active
        FROM vip_members
        WHERE guild_id = ? AND user_id = ?
        """,
        (int(guild_id), int(user_id)),
    )
    return _serialize_vip_member_row(row)


async def get_vip_member(guild_id: int, user_id: int):
    return await asyncio.to_thread(_get_vip_member, guild_id, user_id)


def _default_vip_expiration(now: float | None = None) -> float:
    base = float(now if now is not None else time.time())
    return base + float(VIP_DEFAULT_DURATION_SECONDS)


def _upsert_vip_member(
    guild_id: int,
    user_id: int,
    vip_role_id: int,
    source: str = "automatico",
    expires_at: float | None = None,
    reset_expiration: bool = False,
):
    now = time.time()
    normalized_expiry = _normalize_expiry(expires_at)
    existing = _get_vip_member(guild_id, user_id)
    if existing:
        if normalized_expiry is not None:
            final_expiry = normalized_expiry
        elif reset_expiration:
            final_expiry = _default_vip_expiration(now)
        elif not bool(existing.get("active")):
            final_expiry = _default_vip_expiration(now)
        else:
            final_expiry = _normalize_expiry(existing.get("expires_at")) or _default_vip_expiration(now)
        database.execute(
            """
            UPDATE vip_members
            SET vip_role_id = ?,
                source = ?,
                updated_at = ?,
                expires_at = ?,
                active = 1
            WHERE guild_id = ? AND user_id = ?
            """,
            (
                int(vip_role_id),
                str(source or "automatico"),
                float(now),
                final_expiry,
                int(guild_id),
                int(user_id),
            ),
        )
        return

    final_expiry = normalized_expiry if normalized_expiry is not None else _default_vip_expiration(now)
    database.execute(
        """
        INSERT INTO vip_members (
            guild_id, user_id, vip_role_id, source, created_at, updated_at, expires_at, active
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        """,
        (
            int(guild_id),
            int(user_id),
            int(vip_role_id),
            str(source or "automatico"),
            float(now),
            float(now),
            final_expiry,
        ),
    )


async def upsert_vip_member(
    guild_id: int,
    user_id: int,
    vip_role_id: int,
    source: str = "automatico",
    expires_at: float | None = None,
    reset_expiration: bool = False,
):
    await asyncio.to_thread(
        _upsert_vip_member,
        guild_id,
        user_id,
        vip_role_id,
        source,
        expires_at,
        reset_expiration,
    )


def _extend_vip_member_expiration(guild_id: int, user_id: int, days: int):
    existing = _get_vip_member(guild_id, user_id)
    if not existing:
        return None
    safe_days = max(1, min(3650, int(days)))
    now = time.time()
    current_expiry = _normalize_expiry(existing.get("expires_at"))
    base = current_expiry if current_expiry and current_expiry > now else now
    new_expiry = float(base + (safe_days * 24 * 60 * 60))
    database.execute(
        """
        UPDATE vip_members
        SET expires_at = ?,
            updated_at = ?
        WHERE guild_id = ? AND user_id = ?
        """,
        (new_expiry, float(now), int(guild_id), int(user_id)),
    )
    return new_expiry


async def extend_vip_member_expiration(guild_id: int, user_id: int, days: int):
    return await asyncio.to_thread(_extend_vip_member_expiration, guild_id, user_id, days)


def _reduce_vip_member_expiration(guild_id: int, user_id: int, days: int):
    existing = _get_vip_member(guild_id, user_id)
    if not existing:
        return None
    safe_days = max(1, min(3650, int(days)))
    now = time.time()
    current_expiry = _normalize_expiry(existing.get("expires_at"))
    if not current_expiry:
        current_expiry = now
    new_expiry = float(current_expiry - (safe_days * 24 * 60 * 60))
    database.execute(
        """
        UPDATE vip_members
        SET expires_at = ?,
            updated_at = ?
        WHERE guild_id = ? AND user_id = ?
        """,
        (new_expiry, float(now), int(guild_id), int(user_id)),
    )
    return new_expiry


async def reduce_vip_member_expiration(guild_id: int, user_id: int, days: int):
    return await asyncio.to_thread(_reduce_vip_member_expiration, guild_id, user_id, days)


def _list_expired_active_vip_members(now_ts: float):
    rows = database.fetchall(
        """
        SELECT guild_id, user_id, vip_role_id, source, created_at, updated_at, expires_at, active
        FROM vip_members
        WHERE active = 1
          AND expires_at IS NOT NULL
          AND expires_at <= ?
        ORDER BY expires_at ASC
        """,
        (float(now_ts),),
    )
    return [_serialize_vip_member_row(row) for row in rows]


async def list_expired_active_vip_members(now_ts: float):
    return await asyncio.to_thread(_list_expired_active_vip_members, now_ts)


def _list_active_vip_members_expiring_between(start_ts: float, end_ts: float):
    rows = database.fetchall(
        """
        SELECT guild_id, user_id, vip_role_id, source, created_at, updated_at, expires_at, active
        FROM vip_members
        WHERE active = 1
          AND expires_at IS NOT NULL
          AND expires_at > ?
          AND expires_at <= ?
        ORDER BY expires_at ASC
        """,
        (float(start_ts), float(end_ts)),
    )
    return [_serialize_vip_member_row(row) for row in rows]


async def list_active_vip_members_expiring_between(start_ts: float, end_ts: float):
    return await asyncio.to_thread(_list_active_vip_members_expiring_between, start_ts, end_ts)


def _backfill_active_vip_expirations(guild_id: int, base_now: float | None = None) -> int:
    now = float(base_now if base_now is not None else time.time())
    expires_at = now + float(VIP_DEFAULT_DURATION_SECONDS)
    cursor = database.execute(
        """
        UPDATE vip_members
        SET expires_at = ?,
            updated_at = ?
        WHERE guild_id = ?
          AND active = 1
          AND expires_at IS NULL
        """,
        (expires_at, now, int(guild_id)),
    )
    return int(getattr(cursor, "rowcount", 0) or 0)


async def backfill_active_vip_expirations(guild_id: int, base_now: float | None = None):
    return await asyncio.to_thread(_backfill_active_vip_expirations, guild_id, base_now)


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


def _delete_vip_member(guild_id: int, user_id: int):
    database.execute(
        "DELETE FROM vip_members WHERE guild_id = ? AND user_id = ?",
        (int(guild_id), int(user_id)),
    )


async def delete_vip_member(guild_id: int, user_id: int):
    await asyncio.to_thread(_delete_vip_member, guild_id, user_id)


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
    return [_serialize_vip_member_row(row) for row in rows]


async def list_vip_members(
    guild_id: int,
    q: str = "",
    status: str = "active",
    limit: int = 20,
    offset: int = 0,
):
    return await asyncio.to_thread(_list_vip_members, guild_id, q, status, limit, offset)
