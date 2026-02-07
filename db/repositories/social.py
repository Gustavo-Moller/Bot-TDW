"""
Repository for social media features (Instagram-like system).

Manages posts, likes, and comments for the bot's social feature.
"""

import asyncio

from db import database


# ============================================================================
# Instagram Posts
# ============================================================================

def _upsert_insta_post(message_id: int, channel_id: int, author_id: int, created_at: float):
    database.execute(
        """
        INSERT INTO insta_posts (message_id, channel_id, author_id, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(message_id) DO UPDATE SET
            channel_id = excluded.channel_id,
            author_id = excluded.author_id
        """,
        (int(message_id), int(channel_id), int(author_id), float(created_at)),
    )


async def upsert_insta_post(message_id: int, channel_id: int, author_id: int, created_at: float):
    await asyncio.to_thread(_upsert_insta_post, message_id, channel_id, author_id, created_at)


def _delete_insta_post(message_id: int):
    database.execute("DELETE FROM insta_posts WHERE message_id = ?", (int(message_id),))
    database.execute("DELETE FROM insta_likes WHERE message_id = ?", (int(message_id),))
    database.execute("DELETE FROM insta_comments WHERE message_id = ?", (int(message_id),))


async def delete_insta_post(message_id: int):
    await asyncio.to_thread(_delete_insta_post, message_id)


def _get_insta_post_author(message_id: int):
    row = database.fetchone(
        "SELECT author_id FROM insta_posts WHERE message_id = ?",
        (int(message_id),),
    )
    return int(row[0]) if row else None


async def get_insta_post_author(message_id: int):
    return await asyncio.to_thread(_get_insta_post_author, message_id)


# ============================================================================
# Instagram Likes
# ============================================================================

def _toggle_insta_like(message_id: int, user_id: int, created_at: float) -> bool:
    existing = database.fetchone(
        "SELECT 1 FROM insta_likes WHERE message_id = ? AND user_id = ?",
        (int(message_id), int(user_id)),
    )
    if existing:
        database.execute(
            "DELETE FROM insta_likes WHERE message_id = ? AND user_id = ?",
            (int(message_id), int(user_id)),
        )
        return False
    database.execute(
        """
        INSERT INTO insta_likes (message_id, user_id, created_at)
        VALUES (?, ?, ?)
        """,
        (int(message_id), int(user_id), float(created_at)),
    )
    return True


async def toggle_insta_like(message_id: int, user_id: int, created_at: float) -> bool:
    return await asyncio.to_thread(_toggle_insta_like, message_id, user_id, created_at)


def _get_insta_like_count(message_id: int) -> int:
    row = database.fetchone(
        "SELECT COUNT(1) FROM insta_likes WHERE message_id = ?",
        (int(message_id),),
    )
    return int(row[0]) if row else 0


async def get_insta_like_count(message_id: int) -> int:
    return await asyncio.to_thread(_get_insta_like_count, message_id)


def _get_insta_like_users(message_id: int, limit: int = 25):
    rows = database.fetchall(
        """
        SELECT user_id
        FROM insta_likes
        WHERE message_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (int(message_id), int(limit)),
    )
    return [int(user_id) for (user_id,) in rows]


async def get_insta_like_users(message_id: int, limit: int = 25):
    return await asyncio.to_thread(_get_insta_like_users, message_id, limit)


# ============================================================================
# Instagram Comments
# ============================================================================

def _get_insta_comment_count(message_id: int) -> int:
    row = database.fetchone(
        "SELECT COUNT(1) FROM insta_comments WHERE message_id = ?",
        (int(message_id),),
    )
    return int(row[0]) if row else 0


async def get_insta_comment_count(message_id: int) -> int:
    return await asyncio.to_thread(_get_insta_comment_count, message_id)


def _add_insta_comment(message_id: int, user_id: int, content: str, created_at: float):
    database.execute(
        """
        INSERT INTO insta_comments (message_id, user_id, content, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (int(message_id), int(user_id), str(content), float(created_at)),
    )


async def add_insta_comment(message_id: int, user_id: int, content: str, created_at: float):
    await asyncio.to_thread(_add_insta_comment, message_id, user_id, content, created_at)


def _get_insta_comments(message_id: int, limit: int = 15):
    rows = database.fetchall(
        """
        SELECT user_id, content
        FROM insta_comments
        WHERE message_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (int(message_id), int(limit)),
    )
    return [(int(user_id), str(content)) for user_id, content in rows]


async def get_insta_comments(message_id: int, limit: int = 15):
    return await asyncio.to_thread(_get_insta_comments, message_id, limit)
