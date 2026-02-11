import logging
import time
from db import database

logger = logging.getLogger("db.blacklist")


def init_blacklist_table() -> None:
    """Initialize the blacklist table."""
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS blacklist (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            reason TEXT,
            admin_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )


def add_blacklist(guild_id: int, user_id: int, reason: str, admin_id: int) -> None:
    """Add a user to the blacklist."""
    database.execute(
        """
        INSERT OR REPLACE INTO blacklist (guild_id, user_id, reason, admin_id, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (int(guild_id), int(user_id), reason, int(admin_id), time.time()),
    )


def remove_blacklist(guild_id: int, user_id: int) -> None:
    """Remove a user from the blacklist."""
    database.execute(
        "DELETE FROM blacklist WHERE guild_id = ? AND user_id = ?",
        (int(guild_id), int(user_id)),
    )


def check_blacklist(guild_id: int, user_id: int) -> dict | None:
    """Check if a user is blacklist."""
    row = database.fetchone(
        "SELECT reason, admin_id, created_at FROM blacklist WHERE guild_id = ? AND user_id = ?",
        (int(guild_id), int(user_id)),
    )
    if not row:
        return None
    return {"reason": row[0], "admin_id": row[1], "created_at": row[2]}


def list_blacklist(guild_id: int) -> list[dict]:
    """List all blacklisted users in a guild."""
    rows = database.fetchall(
        "SELECT user_id, reason, admin_id, created_at FROM blacklist WHERE guild_id = ?",
        (int(guild_id),),
    )
    return [
        {
            "user_id": row[0],
            "reason": row[1],
            "admin_id": row[2],
            "created_at": row[3],
        }
        for row in rows
    ]
