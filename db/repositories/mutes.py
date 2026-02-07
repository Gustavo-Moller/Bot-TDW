"""
Repository for mute/punishment management.

Handles temporary and permanent mutes/punishments for guild members.
"""

import asyncio

from db import database


def _get_mute(guild_id: int, user_id: int):
    row = database.fetchone(
        "SELECT role, expires_at, reason FROM mutes WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    if not row:
        return None
    return {"role": row[0], "expires_at": row[1], "reason": row[2]}


async def get_mute(guild_id: int, user_id: int):
    return await asyncio.to_thread(_get_mute, guild_id, user_id)


def _upsert_mute(guild_id: int, user_id: int, role: str, expires_at, reason: str):
    database.execute(
        """
        INSERT INTO mutes (guild_id, user_id, role, expires_at, reason)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            role = excluded.role,
            expires_at = excluded.expires_at,
            reason = excluded.reason
        """,
        (guild_id, user_id, role, expires_at, reason),
    )


async def upsert_mute(guild_id: int, user_id: int, role: str, expires_at, reason: str):
    await asyncio.to_thread(_upsert_mute, guild_id, user_id, role, expires_at, reason)


def _delete_mute(guild_id: int, user_id: int):
    database.execute("DELETE FROM mutes WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))


async def delete_mute(guild_id: int, user_id: int):
    await asyncio.to_thread(_delete_mute, guild_id, user_id)


def _get_expired_mutes(now_ts: float):
    return database.fetchall(
        """
        SELECT guild_id, user_id, role
        FROM mutes
        WHERE expires_at IS NOT NULL AND expires_at <= ?
        """,
        (now_ts,),
    )


async def get_expired_mutes(now_ts: float):
    return await asyncio.to_thread(_get_expired_mutes, now_ts)
