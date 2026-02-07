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
