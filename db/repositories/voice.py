"""
Repository for voice time tracking.

Manages voice channel time tracking and active sessions.
"""

import asyncio

from db import database


# ============================================================================
# Voice Time Tracking
# ============================================================================

def _add_voice_time(guild_id: int, user_id: int, seconds: int):
    database.execute(
        """
        INSERT INTO voice_time (guild_id, user_id, total_seconds)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            total_seconds = voice_time.total_seconds + excluded.total_seconds
        """,
        (guild_id, user_id, int(seconds)),
    )


async def add_voice_time(guild_id: int, user_id: int, seconds: int):
    await asyncio.to_thread(_add_voice_time, guild_id, user_id, seconds)


def _get_voice_time_total(guild_id: int, user_id: int) -> int:
    row = database.fetchone(
        "SELECT total_seconds FROM voice_time WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    return int(row[0]) if row else 0


async def get_voice_time_total(guild_id: int, user_id: int) -> int:
    return await asyncio.to_thread(_get_voice_time_total, guild_id, user_id)


def _get_top_voice_time(guild_id: int, limit: int = 5):
    return database.fetchall(
        """
        SELECT user_id, total_seconds
        FROM voice_time
        WHERE guild_id = ?
        ORDER BY total_seconds DESC
        LIMIT ?
        """,
        (guild_id, int(limit)),
    )


async def get_top_voice_time(guild_id: int, limit: int = 5):
    return await asyncio.to_thread(_get_top_voice_time, guild_id, limit)


def _reset_voice_time(guild_id: int, user_id: int):
    database.execute(
        "DELETE FROM voice_time WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )


async def reset_voice_time(guild_id: int, user_id: int):
    await asyncio.to_thread(_reset_voice_time, guild_id, user_id)


# ============================================================================
# Voice Sessions (Active Connections)
# ============================================================================

def _upsert_voice_session(guild_id: int, user_id: int, started_at: float):
    database.execute(
        """
        INSERT INTO voice_sessions (guild_id, user_id, started_at)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            started_at = excluded.started_at
        """,
        (guild_id, user_id, float(started_at)),
    )


async def upsert_voice_session(guild_id: int, user_id: int, started_at: float):
    await asyncio.to_thread(_upsert_voice_session, guild_id, user_id, started_at)


def _get_voice_session(guild_id: int, user_id: int):
    row = database.fetchone(
        "SELECT started_at FROM voice_sessions WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    return float(row[0]) if row else None


async def get_voice_session(guild_id: int, user_id: int):
    return await asyncio.to_thread(_get_voice_session, guild_id, user_id)


def _get_voice_sessions(guild_id: int):
    rows = database.fetchall(
        "SELECT user_id, started_at FROM voice_sessions WHERE guild_id = ?",
        (guild_id,),
    )
    return {int(user_id): float(started_at) for user_id, started_at in rows}


async def get_voice_sessions(guild_id: int):
    return await asyncio.to_thread(_get_voice_sessions, guild_id)


def _delete_voice_session(guild_id: int, user_id: int):
    database.execute(
        "DELETE FROM voice_sessions WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )


async def delete_voice_session(guild_id: int, user_id: int):
    await asyncio.to_thread(_delete_voice_session, guild_id, user_id)
