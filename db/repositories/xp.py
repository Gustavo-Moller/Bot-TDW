"""
Repository for XP system and member counters.

Handles XP totals, rankings, and member join/leave counters.
"""

import asyncio

from db import database


# ============================================================================
# Counters (Join/Leave/Fakes)
# ============================================================================

def _increment_counters(guild_id: int, user_id: int, joins=0, leaves=0, fakes=0):
    database.execute(
        """
        INSERT INTO counters (guild_id, user_id, total_joins, total_leaves, fakes)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            total_joins = counters.total_joins + excluded.total_joins,
            total_leaves = counters.total_leaves + excluded.total_leaves,
            fakes = counters.fakes + excluded.fakes
        """,
        (guild_id, user_id, joins, leaves, fakes),
    )


async def increment_counters(guild_id: int, user_id: int, joins=0, leaves=0, fakes=0):
    await asyncio.to_thread(_increment_counters, guild_id, user_id, joins, leaves, fakes)


def _get_counter_values(guild_id: int, user_id: int):
    row = database.fetchone(
        "SELECT total_joins, total_leaves, fakes FROM counters WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    if not row:
        return {"total_joins": 0, "total_leaves": 0, "fakes": 0}
    return {"total_joins": row[0], "total_leaves": row[1], "fakes": row[2]}


async def get_counter_values(guild_id: int, user_id: int):
    return await asyncio.to_thread(_get_counter_values, guild_id, user_id)


# ============================================================================
# XP System
# ============================================================================

def _add_xp(guild_id: int, user_id: int, points: int):
    if points <= 0:
        return
    database.execute(
        """
        INSERT INTO xp_totals (guild_id, user_id, total_xp)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            total_xp = xp_totals.total_xp + excluded.total_xp
        """,
        (guild_id, user_id, int(points)),
    )


async def add_xp(guild_id: int, user_id: int, points: int):
    await asyncio.to_thread(_add_xp, guild_id, user_id, points)


def _get_xp_total(guild_id: int, user_id: int) -> int:
    row = database.fetchone(
        "SELECT total_xp FROM xp_totals WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    return int(row[0]) if row else 0


async def get_xp_total(guild_id: int, user_id: int) -> int:
    return await asyncio.to_thread(_get_xp_total, guild_id, user_id)


def _get_top_xp(guild_id: int, limit: int = 10):
    return database.fetchall(
        """
        SELECT user_id, total_xp
        FROM xp_totals
        WHERE guild_id = ?
        ORDER BY total_xp DESC
        LIMIT ?
        """,
        (guild_id, int(limit)),
    )


async def get_top_xp(guild_id: int, limit: int = 10):
    return await asyncio.to_thread(_get_top_xp, guild_id, limit)


def _reset_xp(guild_id: int, user_id: int):
    database.execute(
        "DELETE FROM xp_totals WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )


async def reset_xp(guild_id: int, user_id: int):
    await asyncio.to_thread(_reset_xp, guild_id, user_id)
