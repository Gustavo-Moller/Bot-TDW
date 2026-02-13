import logging
import time
from db import database

logger = logging.getLogger("db.warns")


def init_warns_table() -> None:
    """Initialize the warns table."""
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS warns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_warns_guild_user ON warns (guild_id, user_id)"
    )


def count_warns(guild_id: int, user_id: int) -> int:
    """Count active warns for a user."""
    row = database.fetchone(
        "SELECT COUNT(*) FROM warns WHERE guild_id = ? AND user_id = ?",
        (int(guild_id), int(user_id)),
    )
    return row[0] if row else 0


def add_warn(guild_id: int, user_id: int, admin_id: int, reason: str) -> tuple[int, int]:
    """Add a warn to a user. Returns (warn_id, total_count)."""
    params = (int(guild_id), int(user_id), int(admin_id), reason, time.time())
    if database.current_backend() == "postgres":
        row = database.fetchone(
            """
            INSERT INTO warns (guild_id, user_id, admin_id, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            params,
        )
    else:
        database.execute(
            """
            INSERT INTO warns (guild_id, user_id, admin_id, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            params,
        )
        row = database.fetchone("SELECT last_insert_rowid()")
    warn_id = row[0] if row else 0
    
    # Get total count
    total = count_warns(guild_id, user_id)
    return warn_id, total


def remove_warn(warn_id: int, guild_id: int) -> bool:
    """Remove a specific warn by ID. Returns True if deleted."""
    # Check guild_id to accept deletion only from same guild
    row = database.fetchone(
        "SELECT 1 FROM warns WHERE id = ? AND guild_id = ?",
        (int(warn_id), int(guild_id)),
    )
    if not row:
        return False
    
    database.execute("DELETE FROM warns WHERE id = ?", (int(warn_id),))
    return True


def clear_warns(guild_id: int, user_id: int) -> int:
    """Clear all warns from a user. Returns count of deleted warns."""
    # Count first
    row = database.fetchone(
        "SELECT COUNT(*) FROM warns WHERE guild_id = ? AND user_id = ?",
        (int(guild_id), int(user_id)),
    )
    count = row[0] if row else 0
    
    if count > 0:
        database.execute(
            "DELETE FROM warns WHERE guild_id = ? AND user_id = ?",
            (int(guild_id), int(user_id)),
        )
    return count


def list_warns(guild_id: int, user_id: int, limit: int = 50) -> list[dict]:
    """List warns for a user."""
    rows = database.fetchall(
        """
        SELECT id, admin_id, reason, created_at
        FROM warns
        WHERE guild_id = ? AND user_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (int(guild_id), int(user_id), limit),
    )
    return [
        {
            "id": row[0],
            "admin_id": row[1],
            "reason": row[2],
            "created_at": row[3],
        }
        for row in rows
    ]
