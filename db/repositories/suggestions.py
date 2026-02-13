"""
Suggestions Repository

Manages suggestion records and votes in SQLite.
"""

import logging
import time
from db import database

logger = logging.getLogger("db.suggestions")


def init_suggestions_tables() -> None:
    """Initialize the suggestions and suggestion_votes tables."""
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL DEFAULT 0,
            channel_id INTEGER NOT NULL DEFAULT 0,
            content TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            created_at REAL NOT NULL
        )
        """
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_suggestions_guild ON suggestions (guild_id)"
    )
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS suggestion_votes (
            guild_id INTEGER NOT NULL,
            suggestion_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            vote INTEGER NOT NULL,
            PRIMARY KEY (guild_id, suggestion_id, user_id)
        )
        """
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_suggestion_votes_suggestion ON suggestion_votes (suggestion_id)"
    )


def create_suggestion(guild_id: int, user_id: int, content: str) -> int:
    """Create a new suggestion. Returns the suggestion ID."""
    params = (int(guild_id), int(user_id), content, time.time())
    if database.current_backend() == "postgres":
        row = database.fetchone(
            """
            INSERT INTO suggestions (guild_id, user_id, content, created_at)
            VALUES (?, ?, ?, ?)
            RETURNING id
            """,
            params,
        )
    else:
        database.execute(
            """
            INSERT INTO suggestions (guild_id, user_id, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            params,
        )
        row = database.fetchone("SELECT last_insert_rowid()")
    return row[0] if row else 0


def set_suggestion_message(suggestion_id: int, message_id: int, channel_id: int) -> None:
    """Store the Discord message ID and channel ID for a suggestion."""
    database.execute(
        "UPDATE suggestions SET message_id = ?, channel_id = ? WHERE id = ?",
        (int(message_id), int(channel_id), int(suggestion_id)),
    )


def get_suggestion(suggestion_id: int, guild_id: int) -> dict | None:
    """Get a suggestion by ID. Returns dict or None."""
    row = database.fetchone(
        """
        SELECT id, guild_id, user_id, message_id, channel_id, content, status, created_at
        FROM suggestions
        WHERE id = ? AND guild_id = ?
        """,
        (int(suggestion_id), int(guild_id)),
    )
    if not row:
        return None
    return {
        "id": row[0],
        "guild_id": row[1],
        "user_id": row[2],
        "message_id": row[3],
        "channel_id": row[4],
        "content": row[5],
        "status": row[6],
        "created_at": row[7],
    }


def get_suggestion_by_message(message_id: int) -> dict | None:
    """Get a suggestion by its Discord message ID."""
    row = database.fetchone(
        """
        SELECT id, guild_id, user_id, message_id, channel_id, content, status, created_at
        FROM suggestions
        WHERE message_id = ?
        """,
        (int(message_id),),
    )
    if not row:
        return None
    return {
        "id": row[0],
        "guild_id": row[1],
        "user_id": row[2],
        "message_id": row[3],
        "channel_id": row[4],
        "content": row[5],
        "status": row[6],
        "created_at": row[7],
    }


def update_suggestion_status(suggestion_id: int, guild_id: int, status: str) -> bool:
    """Update a suggestion's status. Returns True if updated."""
    valid = {"open", "approved", "rejected"}
    if status not in valid:
        return False
    row = database.fetchone(
        "SELECT 1 FROM suggestions WHERE id = ? AND guild_id = ?",
        (int(suggestion_id), int(guild_id)),
    )
    if not row:
        return False
    database.execute(
        "UPDATE suggestions SET status = ? WHERE id = ? AND guild_id = ?",
        (status, int(suggestion_id), int(guild_id)),
    )
    return True


def add_vote(suggestion_id: int, guild_id: int, user_id: int, vote: int) -> tuple[int, int]:
    """Add or update a vote. vote must be +1 or -1. Returns (upvotes, downvotes)."""
    vote = 1 if vote > 0 else -1
    # Upsert: replace if exists
    database.execute(
        """
        INSERT INTO suggestion_votes (guild_id, suggestion_id, user_id, vote)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (guild_id, suggestion_id, user_id)
        DO UPDATE SET vote = excluded.vote
        """,
        (int(guild_id), int(suggestion_id), int(user_id), vote),
    )
    return get_vote_counts(suggestion_id)


def remove_vote(suggestion_id: int, guild_id: int, user_id: int) -> tuple[int, int]:
    """Remove a user's vote. Returns (upvotes, downvotes)."""
    database.execute(
        "DELETE FROM suggestion_votes WHERE suggestion_id = ? AND guild_id = ? AND user_id = ?",
        (int(suggestion_id), int(guild_id), int(user_id)),
    )
    return get_vote_counts(suggestion_id)


def get_vote_counts(suggestion_id: int) -> tuple[int, int]:
    """Get vote counts. Returns (upvotes, downvotes)."""
    row = database.fetchone(
        "SELECT COALESCE(SUM(CASE WHEN vote = 1 THEN 1 ELSE 0 END), 0), "
        "COALESCE(SUM(CASE WHEN vote = -1 THEN 1 ELSE 0 END), 0) "
        "FROM suggestion_votes WHERE suggestion_id = ?",
        (int(suggestion_id),),
    )
    return (row[0], row[1]) if row else (0, 0)


def get_user_vote(suggestion_id: int, guild_id: int, user_id: int) -> int | None:
    """Get user's current vote (+1, -1 or None)."""
    row = database.fetchone(
        "SELECT vote FROM suggestion_votes WHERE suggestion_id = ? AND guild_id = ? AND user_id = ?",
        (int(suggestion_id), int(guild_id), int(user_id)),
    )
    return row[0] if row else None
