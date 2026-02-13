import time
from typing import Any
from db import database
from db.schema_helpers import ensure_column, ensure_index
from .common import _normalize_guild_id



# ============================================================================
# CUSTOM EMBEDS TABLE AND CRUD
# ============================================================================


def init_custom_embeds_table() -> None:
    """Initialize the custom_embeds table for guild-specific embed storage.
    
    Creates the table with columns for embed metadata:
    - id: Auto-incrementing primary key
    - guild_id: Foreign key to guild
    - name: Embed identifier
    - channel_id: Associated Discord channel
    - description, image_url, color: Embed content fields
    - created_at, updated_at: Timestamps
    """
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS custom_embeds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            channel_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            image_url TEXT NOT NULL,
            color TEXT NOT NULL,
            sent_channel_id INTEGER NOT NULL DEFAULT 0,
            sent_message_id INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    ensure_index("idx_custom_embeds_guild", "custom_embeds", "guild_id")
    ensure_column("custom_embeds", "color TEXT NOT NULL DEFAULT ''")
    ensure_column("custom_embeds", "sent_channel_id INTEGER NOT NULL DEFAULT 0")
    ensure_column("custom_embeds", "sent_message_id INTEGER NOT NULL DEFAULT 0")
    ensure_column("custom_embeds", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    ensure_index(
        "idx_custom_embeds_tenant_guild",
        "custom_embeds",
        "tenant_owner_id, guild_id",
    )


def list_custom_embeds(guild_id: int) -> list[dict]:
    """List all custom embeds for a guild.
    
    Args:
        guild_id: Discord guild ID.
        
    Returns:
        List of embed dictionaries with id, name, channel_id, description,
        image_url, and color fields. Sorted by name (case-insensitive).
    """
    rows = database.fetchall(
        """
        SELECT id, name, channel_id, description, image_url, color, sent_channel_id, sent_message_id
        FROM custom_embeds
        WHERE guild_id = ?
        ORDER BY LOWER(name)
        """,
        (_normalize_guild_id(guild_id),),
    )
    return [
        {
            "id": int(row[0]),
            "name": str(row[1] or ""),
            "channel_id": int(row[2] or 0),
            "description": str(row[3] or ""),
            "image_url": str(row[4] or ""),
            "color": str(row[5] or ""),
            "sent_channel_id": int(row[6] or 0),
            "sent_message_id": int(row[7] or 0),
        }
        for row in rows
    ]


def get_custom_embed(guild_id: int, embed_id: int) -> dict | None:
    """Retrieve a specific custom embed by ID.
    
    Args:
        guild_id: Discord guild ID.
        embed_id: Embed database ID.
        
    Returns:
        Embed dictionary if found, None otherwise.
    """
    row = database.fetchone(
        """
        SELECT id, name, channel_id, description, image_url, color, sent_channel_id, sent_message_id
        FROM custom_embeds
        WHERE guild_id = ? AND id = ?
        """,
        (_normalize_guild_id(guild_id), int(embed_id)),
    )
    if not row:
        return None
    return {
        "id": int(row[0]),
        "name": str(row[1] or ""),
        "channel_id": int(row[2] or 0),
        "description": str(row[3] or ""),
        "image_url": str(row[4] or ""),
        "color": str(row[5] or ""),
        "sent_channel_id": int(row[6] or 0),
        "sent_message_id": int(row[7] or 0),
    }


def create_custom_embed(
    guild_id: int,
    name: str,
    channel_id: int,
    description: str,
    image_url: str,
    color: str,
) -> int:
    """Create a new custom embed for a guild.
    
    Args:
        guild_id: Discord guild ID.
        name: Embed identifier name.
        channel_id: Associated Discord channel ID.
        description: Embed content description.
        image_url: Embed image URL.
        color: Embed color hex code.
        
    Returns:
        New embed database ID, or 0 if insertion failed.
    """
    now = time.time()
    params = (
        _normalize_guild_id(guild_id),
        str(name),
        int(channel_id),
        str(description),
        str(image_url),
        str(color),
        float(now),
        float(now),
    )
    if database.current_backend() == "postgres":
        row = database.fetchone(
            """
            INSERT INTO custom_embeds (
                guild_id, name, channel_id, description, image_url, color, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            params,
        )
    else:
        database.execute(
            """
            INSERT INTO custom_embeds (
                guild_id, name, channel_id, description, image_url, color, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            params,
        )
        row = database.fetchone("SELECT last_insert_rowid()")
    return int(row[0]) if row else 0


def update_custom_embed(
    guild_id: int,
    embed_id: int,
    name: str,
    channel_id: int,
    description: str,
    image_url: str,
    color: str,
) -> None:
    """Update an existing custom embed.
    
    Args:
        guild_id: Discord guild ID.
        embed_id: Embed database ID to update.
        name: New embed identifier name.
        channel_id: New associated Discord channel ID.
        description: New embed content description.
        image_url: New embed image URL.
        color: New embed color hex code.
    """
    now = time.time()
    database.execute(
        """
        UPDATE custom_embeds
        SET name = ?, channel_id = ?, description = ?, image_url = ?, color = ?, updated_at = ?
        WHERE guild_id = ? AND id = ?
        """,
        (
            str(name),
            int(channel_id),
            str(description),
            str(image_url),
            str(color),
            float(now),
            _normalize_guild_id(guild_id),
            int(embed_id),
        ),
    )


def delete_custom_embed(guild_id: int, embed_id: int) -> None:
    """Delete a custom embed.
    
    Args:
        guild_id: Discord guild ID.
        embed_id: Embed database ID to delete.
    """
    database.execute(
        "DELETE FROM custom_embeds WHERE guild_id = ? AND id = ?",
        (_normalize_guild_id(guild_id), int(embed_id)),
    )


def set_custom_embed_sent_message(
    guild_id: int,
    embed_id: int,
    sent_channel_id: int,
    sent_message_id: int,
) -> None:
    """Stores the last sent message reference for update-on-send behavior."""
    now = time.time()
    database.execute(
        """
        UPDATE custom_embeds
        SET sent_channel_id = ?, sent_message_id = ?, updated_at = ?
        WHERE guild_id = ? AND id = ?
        """,
        (
            int(sent_channel_id or 0),
            int(sent_message_id or 0),
            float(now),
            _normalize_guild_id(guild_id),
            int(embed_id),
        ),
    )
