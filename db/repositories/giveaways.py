"""
Giveaways Repository

Manages giveaway records and participant entries in SQLite.
"""

import logging
import random
import time
from db import database

logger = logging.getLogger("db.giveaways")


def init_giveaways_tables() -> None:
    """Initialize the giveaways and giveaway_entries tables."""
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL DEFAULT 0,
            message_id INTEGER NOT NULL DEFAULT 0,
            host_id INTEGER NOT NULL,
            prize TEXT NOT NULL,
            winners_count INTEGER NOT NULL DEFAULT 1,
            ends_at REAL NOT NULL,
            ended INTEGER NOT NULL DEFAULT 0,
            cancelled INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL
        )
        """
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_giveaways_guild ON giveaways (guild_id)"
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_giveaways_active ON giveaways (ended, ends_at)"
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_giveaways_message_id ON giveaways (message_id)"
    )
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS giveaway_entries (
            giveaway_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            entered_at REAL NOT NULL,
            PRIMARY KEY (giveaway_id, user_id)
        )
        """
    )


def create_giveaway(
    guild_id: int,
    host_id: int,
    prize: str,
    winners_count: int,
    ends_at: float,
) -> int:
    """Create a new giveaway. Returns giveaway ID."""
    params = (int(guild_id), int(host_id), prize, max(1, int(winners_count)), ends_at, time.time())
    if database.current_backend() == "postgres":
        row = database.fetchone(
            """
            INSERT INTO giveaways (guild_id, host_id, prize, winners_count, ends_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            params,
        )
    else:
        database.execute(
            """
            INSERT INTO giveaways (guild_id, host_id, prize, winners_count, ends_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            params,
        )
        row = database.fetchone("SELECT last_insert_rowid()")
    return row[0] if row else 0


def set_giveaway_message(giveaway_id: int, message_id: int, channel_id: int) -> None:
    """Store the Discord message ID and channel ID."""
    database.execute(
        "UPDATE giveaways SET message_id = ?, channel_id = ? WHERE id = ?",
        (int(message_id), int(channel_id), int(giveaway_id)),
    )


def upsert_giveaway_record(
    *,
    giveaway_id: int,
    guild_id: int,
    channel_id: int,
    message_id: int,
    host_id: int,
    prize: str,
    winners_count: int,
    ends_at: float,
    created_at: float | None = None,
) -> None:
    """Garante que o sorteio exista (ou seja atualizado) no banco."""
    if created_at is None:
        created_at = time.time()
    params = (
        int(giveaway_id),
        int(guild_id),
        int(channel_id),
        int(message_id),
        int(host_id),
        str(prize or "").strip()[:500] or "Sorteio",
        max(1, int(winners_count or 1)),
        float(ends_at or 0.0),
        float(created_at),
    )
    if database.current_backend() == "postgres":
        database.execute(
            """
            INSERT INTO giveaways (
                id, guild_id, channel_id, message_id, host_id,
                prize, winners_count, ends_at, ended, cancelled, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
            ON CONFLICT(id) DO UPDATE SET
                guild_id = excluded.guild_id,
                channel_id = excluded.channel_id,
                message_id = excluded.message_id,
                host_id = excluded.host_id,
                prize = excluded.prize,
                winners_count = excluded.winners_count,
                ends_at = excluded.ends_at
            """,
            params,
        )
        return

    # SQLite
    database.execute(
        """
        INSERT INTO giveaways (
            id, guild_id, channel_id, message_id, host_id,
            prize, winners_count, ends_at, ended, cancelled, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
        ON CONFLICT(id) DO UPDATE SET
            guild_id = excluded.guild_id,
            channel_id = excluded.channel_id,
            message_id = excluded.message_id,
            host_id = excluded.host_id,
            prize = excluded.prize,
            winners_count = excluded.winners_count,
            ends_at = excluded.ends_at
        """,
        params,
    )


def get_giveaway(giveaway_id: int) -> dict | None:
    """Get a giveaway by ID."""
    row = database.fetchone(
        """
        SELECT id, guild_id, channel_id, message_id, host_id, prize,
               winners_count, ends_at, ended, cancelled, created_at
        FROM giveaways WHERE id = ?
        """,
        (int(giveaway_id),),
    )
    if not row:
        return None
    return _row_to_dict(row)


def get_giveaway_by_message(message_id: int) -> dict | None:
    """Get a giveaway by its Discord message ID."""
    row = database.fetchone(
        """
        SELECT id, guild_id, channel_id, message_id, host_id, prize,
               winners_count, ends_at, ended, cancelled, created_at
        FROM giveaways WHERE message_id = ?
        """,
        (int(message_id),),
    )
    if not row:
        return None
    return _row_to_dict(row)


def get_active_giveaways() -> list[dict]:
    """Get all active (non-ended) giveaways that have passed their end time."""
    rows = database.fetchall(
        """
        SELECT id, guild_id, channel_id, message_id, host_id, prize,
               winners_count, ends_at, ended, cancelled, created_at
        FROM giveaways
        WHERE ended = 0 AND cancelled = 0 AND ends_at <= ?
        """,
        (time.time(),),
    )
    return [_row_to_dict(row) for row in rows]


def get_guild_active_giveaways(guild_id: int) -> list[dict]:
    """Get all active giveaways for a guild."""
    rows = database.fetchall(
        """
        SELECT id, guild_id, channel_id, message_id, host_id, prize,
               winners_count, ends_at, ended, cancelled, created_at
        FROM giveaways
        WHERE guild_id = ? AND ended = 0 AND cancelled = 0
        ORDER BY ends_at ASC
        """,
        (int(guild_id),),
    )
    return [_row_to_dict(row) for row in rows]


def get_recent_guild_channel_giveaways(
    guild_id: int,
    channel_id: int,
    limit: int = 5,
) -> list[dict]:
    """Retorna sorteios recentes de um canal especifico da guild."""
    rows = database.fetchall(
        """
        SELECT id, guild_id, channel_id, message_id, host_id, prize,
               winners_count, ends_at, ended, cancelled, created_at
        FROM giveaways
        WHERE guild_id = ? AND channel_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (int(guild_id), int(channel_id), max(1, int(limit))),
    )
    return [_row_to_dict(row) for row in rows]


def add_entry(giveaway_id: int, user_id: int) -> bool:
    """Add a participant. Returns True if added, False if already entered."""
    try:
        if database.current_backend() == "postgres":
            row = database.fetchone(
                """
                INSERT INTO giveaway_entries (giveaway_id, user_id, entered_at)
                VALUES (?, ?, ?)
                ON CONFLICT (giveaway_id, user_id) DO NOTHING
                RETURNING 1
                """,
                (int(giveaway_id), int(user_id), time.time()),
            )
            return row is not None

        database.execute(
            "INSERT OR IGNORE INTO giveaway_entries (giveaway_id, user_id, entered_at) VALUES (?, ?, ?)",
            (int(giveaway_id), int(user_id), time.time()),
        )
        row = database.fetchone("SELECT changes()")
        return bool(row and int(row[0]) > 0)
    except Exception:
        return False


def remove_entry(giveaway_id: int, user_id: int) -> bool:
    """Remove a participant. Returns True if removed."""
    row = database.fetchone(
        "SELECT 1 FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
        (int(giveaway_id), int(user_id)),
    )
    if not row:
        return False
    database.execute(
        "DELETE FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
        (int(giveaway_id), int(user_id)),
    )
    return True


def has_entered(giveaway_id: int, user_id: int) -> bool:
    """Check if user has entered."""
    row = database.fetchone(
        "SELECT 1 FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
        (int(giveaway_id), int(user_id)),
    )
    return row is not None


def get_entries(giveaway_id: int) -> list[int]:
    """Get all participant user IDs."""
    rows = database.fetchall(
        "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?",
        (int(giveaway_id),),
    )
    return [row[0] for row in rows]


def count_entries(giveaway_id: int) -> int:
    """Count participants."""
    row = database.fetchone(
        "SELECT COUNT(*) FROM giveaway_entries WHERE giveaway_id = ?",
        (int(giveaway_id),),
    )
    return row[0] if row else 0


def end_giveaway(giveaway_id: int) -> None:
    """Mark a giveaway as ended."""
    database.execute(
        "UPDATE giveaways SET ended = 1 WHERE id = ?",
        (int(giveaway_id),),
    )


def cancel_giveaway(giveaway_id: int) -> None:
    """Mark a giveaway as cancelled."""
    database.execute(
        "UPDATE giveaways SET cancelled = 1, ended = 1 WHERE id = ?",
        (int(giveaway_id),),
    )


def pick_winners(giveaway_id: int, count: int) -> list[int]:
    """Randomly pick winners from entries. Returns list of user IDs."""
    entries = get_entries(giveaway_id)
    if not entries:
        return []
    return random.sample(entries, min(count, len(entries)))


def _row_to_dict(row: tuple) -> dict:
    """Convert a row tuple to a dict."""
    return {
        "id": row[0],
        "guild_id": row[1],
        "channel_id": row[2],
        "message_id": row[3],
        "host_id": row[4],
        "prize": row[5],
        "winners_count": row[6],
        "ends_at": row[7],
        "ended": bool(row[8]),
        "cancelled": bool(row[9]),
        "created_at": row[10],
    }
