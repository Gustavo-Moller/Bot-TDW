"""Persistencia de snapshots diarios para grafico de crescimento de membros."""

from __future__ import annotations

import time
from collections.abc import Iterable

from db import database


def init_member_growth_table() -> None:
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS member_growth_daily (
            guild_id INTEGER NOT NULL,
            day_key TEXT NOT NULL,
            member_count INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL,
            PRIMARY KEY (guild_id, day_key)
        )
        """
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_member_growth_daily_guild_day "
        "ON member_growth_daily (guild_id, day_key)"
    )


def upsert_member_growth_snapshot(guild_id: int, day_key: str, member_count: int) -> None:
    now = float(time.time())
    database.execute(
        """
        INSERT INTO member_growth_daily (guild_id, day_key, member_count, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (guild_id, day_key)
        DO UPDATE SET
            member_count = excluded.member_count,
            updated_at = excluded.updated_at
        """,
        (int(guild_id), str(day_key), int(member_count), now),
    )


def list_member_growth_snapshots(guild_id: int, day_keys: Iterable[str]) -> dict[str, int]:
    keys = [str(k) for k in day_keys if str(k).strip()]
    if not keys:
        return {}
    placeholders = ", ".join(["?"] * len(keys))
    rows = database.fetchall(
        f"""
        SELECT day_key, member_count
        FROM member_growth_daily
        WHERE guild_id = ? AND day_key IN ({placeholders})
        """,
        (int(guild_id), *keys),
    )
    return {str(row[0]): int(row[1] or 0) for row in rows}
