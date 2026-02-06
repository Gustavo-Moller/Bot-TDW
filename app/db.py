import asyncio
import json
import os
import sqlite3
import threading
import time

from db import repositories as guild_repositories

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
MUTES_FILE = os.path.join(DATA_DIR, "mutes.json")
COUNTERS_FILE = os.path.join(DATA_DIR, "counters.json")
DB_PATH = os.path.join(DATA_DIR, "bot.db")

_db_conn = None
_db_lock = threading.Lock()


def _load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _get_db():
    global _db_conn
    if _db_conn is None:
        _db_conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None, check_same_thread=False)
        _db_conn.execute("PRAGMA journal_mode=WAL")
        _db_conn.execute("PRAGMA synchronous=NORMAL")
    return _db_conn


def _db_execute(query: str, params: tuple = ()):
    conn = _get_db()
    with _db_lock:
        conn.execute(query, params)


def _db_fetchone(query: str, params: tuple = ()):
    conn = _get_db()
    with _db_lock:
        cur = conn.execute(query, params)
        return cur.fetchone()


def _db_fetchall(query: str, params: tuple = ()):
    conn = _get_db()
    with _db_lock:
        cur = conn.execute(query, params)
        return cur.fetchall()


def _table_has_rows(table: str) -> bool:
    row = _db_fetchone(f"SELECT 1 FROM {table} LIMIT 1")
    return row is not None


def _migrate_json_data():
    if os.path.exists(MUTES_FILE) and not _table_has_rows("mutes"):
        data = _load_json(MUTES_FILE, {})
        for guild_id, users in data.items():
            for user_id, info in users.items():
                _db_execute(
                    """
                    INSERT OR REPLACE INTO mutes (guild_id, user_id, role, expires_at, reason)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        int(guild_id),
                        int(user_id),
                        info.get("role") or "castigo",
                        info.get("expires_at"),
                        info.get("reason") or "Sem motivo",
                    ),
                )

    if os.path.exists(COUNTERS_FILE) and not _table_has_rows("counters"):
        data = _load_json(COUNTERS_FILE, {})
        for guild_id, users in data.items():
            for user_id, info in users.items():
                _db_execute(
                    """
                    INSERT OR REPLACE INTO counters (guild_id, user_id, total_joins, total_leaves, fakes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        int(guild_id),
                        int(user_id),
                        int(info.get("total_joins", 0)),
                        int(info.get("total_leaves", 0)),
                        int(info.get("fakes", 0)),
                    ),
                )


def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS mutes (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            expires_at REAL,
            reason TEXT,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS counters (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            total_joins INTEGER NOT NULL DEFAULT 0,
            total_leaves INTEGER NOT NULL DEFAULT 0,
            fakes INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS voice_time (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            total_seconds INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS voice_sessions (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            started_at REAL NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS xp_totals (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            total_xp INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS insta_posts (
            message_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            author_id INTEGER NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS insta_likes (
            message_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (message_id, user_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS insta_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS vip_calls (
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, owner_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS vip_custom_roles (
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            role_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, owner_id)
        )
        """
    )
    _db_execute(
        """
        CREATE TABLE IF NOT EXISTS vip_shawty_assignments (
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            target_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, owner_id, target_id)
        )
        """
    )
    guild_repositories.init_guild_config_table()
    guild_repositories.init_custom_embeds_table()
    _migrate_json_data()


def _increment_counters(guild_id: int, user_id: int, joins=0, leaves=0, fakes=0):
    _db_execute(
        """
        INSERT INTO counters (guild_id, user_id, total_joins, total_leaves, fakes)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            total_joins = total_joins + excluded.total_joins,
            total_leaves = total_leaves + excluded.total_leaves,
            fakes = fakes + excluded.fakes
        """,
        (guild_id, user_id, joins, leaves, fakes),
    )


async def increment_counters(guild_id: int, user_id: int, joins=0, leaves=0, fakes=0):
    await asyncio.to_thread(_increment_counters, guild_id, user_id, joins, leaves, fakes)


def _get_counter_values(guild_id: int, user_id: int):
    row = _db_fetchone(
        "SELECT total_joins, total_leaves, fakes FROM counters WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    if not row:
        return {"total_joins": 0, "total_leaves": 0, "fakes": 0}
    return {"total_joins": row[0], "total_leaves": row[1], "fakes": row[2]}


async def get_counter_values(guild_id: int, user_id: int):
    return await asyncio.to_thread(_get_counter_values, guild_id, user_id)


def _get_mute(guild_id: int, user_id: int):
    row = _db_fetchone(
        "SELECT role, expires_at, reason FROM mutes WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    if not row:
        return None
    return {"role": row[0], "expires_at": row[1], "reason": row[2]}


async def get_mute(guild_id: int, user_id: int):
    return await asyncio.to_thread(_get_mute, guild_id, user_id)


def _upsert_mute(guild_id: int, user_id: int, role: str, expires_at, reason: str):
    _db_execute(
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
    _db_execute("DELETE FROM mutes WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))


async def delete_mute(guild_id: int, user_id: int):
    await asyncio.to_thread(_delete_mute, guild_id, user_id)


def _get_vip_call(guild_id: int, owner_id: int):
    row = _db_fetchone(
        "SELECT channel_id FROM vip_calls WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )
    if not row:
        return None
    return int(row[0])


async def get_vip_call(guild_id: int, owner_id: int):
    return await asyncio.to_thread(_get_vip_call, guild_id, owner_id)


def _upsert_vip_call(guild_id: int, owner_id: int, channel_id: int):
    _db_execute(
        """
        INSERT INTO vip_calls (guild_id, owner_id, channel_id, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(guild_id, owner_id) DO UPDATE SET
            channel_id = excluded.channel_id
        """,
        (guild_id, owner_id, channel_id, time.time()),
    )


async def upsert_vip_call(guild_id: int, owner_id: int, channel_id: int):
    await asyncio.to_thread(_upsert_vip_call, guild_id, owner_id, channel_id)


def _clear_vip_call(guild_id: int, owner_id: int):
    _db_execute(
        "DELETE FROM vip_calls WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )


async def clear_vip_call(guild_id: int, owner_id: int):
    await asyncio.to_thread(_clear_vip_call, guild_id, owner_id)


def _get_vip_custom_role(guild_id: int, owner_id: int):
    row = _db_fetchone(
        "SELECT role_id FROM vip_custom_roles WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )
    if not row:
        return None
    return int(row[0])


async def get_vip_custom_role(guild_id: int, owner_id: int):
    return await asyncio.to_thread(_get_vip_custom_role, guild_id, owner_id)


def _upsert_vip_custom_role(guild_id: int, owner_id: int, role_id: int):
    _db_execute(
        """
        INSERT INTO vip_custom_roles (guild_id, owner_id, role_id, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(guild_id, owner_id) DO UPDATE SET
            role_id = excluded.role_id
        """,
        (guild_id, owner_id, role_id, time.time()),
    )


async def upsert_vip_custom_role(guild_id: int, owner_id: int, role_id: int):
    await asyncio.to_thread(_upsert_vip_custom_role, guild_id, owner_id, role_id)


def _list_shawty_targets(guild_id: int, owner_id: int):
    rows = _db_fetchall(
        "SELECT target_id FROM vip_shawty_assignments WHERE guild_id = ? AND owner_id = ?",
        (guild_id, owner_id),
    )
    return [int(row[0]) for row in rows]


async def list_shawty_targets(guild_id: int, owner_id: int):
    return await asyncio.to_thread(_list_shawty_targets, guild_id, owner_id)


def _add_shawty_target(guild_id: int, owner_id: int, target_id: int):
    _db_execute(
        """
        INSERT OR IGNORE INTO vip_shawty_assignments (guild_id, owner_id, target_id, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (guild_id, owner_id, target_id, time.time()),
    )


async def add_shawty_target(guild_id: int, owner_id: int, target_id: int):
    await asyncio.to_thread(_add_shawty_target, guild_id, owner_id, target_id)


def _remove_shawty_target(guild_id: int, owner_id: int, target_id: int):
    _db_execute(
        "DELETE FROM vip_shawty_assignments WHERE guild_id = ? AND owner_id = ? AND target_id = ?",
        (guild_id, owner_id, target_id),
    )


async def remove_shawty_target(guild_id: int, owner_id: int, target_id: int):
    await asyncio.to_thread(_remove_shawty_target, guild_id, owner_id, target_id)


def _get_expired_mutes(now_ts: float):
    return _db_fetchall(
        """
        SELECT guild_id, user_id, role
        FROM mutes
        WHERE expires_at IS NOT NULL AND expires_at <= ?
        """,
        (now_ts,),
    )


async def get_expired_mutes(now_ts: float):
    return await asyncio.to_thread(_get_expired_mutes, now_ts)


def _add_voice_time(guild_id: int, user_id: int, seconds: int):
    _db_execute(
        """
        INSERT INTO voice_time (guild_id, user_id, total_seconds)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            total_seconds = total_seconds + excluded.total_seconds
        """,
        (guild_id, user_id, int(seconds)),
    )


async def add_voice_time(guild_id: int, user_id: int, seconds: int):
    await asyncio.to_thread(_add_voice_time, guild_id, user_id, seconds)


def _get_voice_time_total(guild_id: int, user_id: int) -> int:
    row = _db_fetchone(
        "SELECT total_seconds FROM voice_time WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    return int(row[0]) if row else 0


async def get_voice_time_total(guild_id: int, user_id: int) -> int:
    return await asyncio.to_thread(_get_voice_time_total, guild_id, user_id)


def _get_top_voice_time(guild_id: int, limit: int = 5):
    return _db_fetchall(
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
    _db_execute(
        "DELETE FROM voice_time WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )


async def reset_voice_time(guild_id: int, user_id: int):
    await asyncio.to_thread(_reset_voice_time, guild_id, user_id)


def _upsert_voice_session(guild_id: int, user_id: int, started_at: float):
    _db_execute(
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
    row = _db_fetchone(
        "SELECT started_at FROM voice_sessions WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    return float(row[0]) if row else None


async def get_voice_session(guild_id: int, user_id: int):
    return await asyncio.to_thread(_get_voice_session, guild_id, user_id)


def _get_voice_sessions(guild_id: int):
    rows = _db_fetchall(
        "SELECT user_id, started_at FROM voice_sessions WHERE guild_id = ?",
        (guild_id,),
    )
    return {int(user_id): float(started_at) for user_id, started_at in rows}


async def get_voice_sessions(guild_id: int):
    return await asyncio.to_thread(_get_voice_sessions, guild_id)


def _delete_voice_session(guild_id: int, user_id: int):
    _db_execute(
        "DELETE FROM voice_sessions WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )


async def delete_voice_session(guild_id: int, user_id: int):
    await asyncio.to_thread(_delete_voice_session, guild_id, user_id)


def _add_xp(guild_id: int, user_id: int, points: int):
    if points <= 0:
        return
    _db_execute(
        """
        INSERT INTO xp_totals (guild_id, user_id, total_xp)
        VALUES (?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
            total_xp = total_xp + excluded.total_xp
        """,
        (guild_id, user_id, int(points)),
    )


async def add_xp(guild_id: int, user_id: int, points: int):
    await asyncio.to_thread(_add_xp, guild_id, user_id, points)


def _get_xp_total(guild_id: int, user_id: int) -> int:
    row = _db_fetchone(
        "SELECT total_xp FROM xp_totals WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )
    return int(row[0]) if row else 0


async def get_xp_total(guild_id: int, user_id: int) -> int:
    return await asyncio.to_thread(_get_xp_total, guild_id, user_id)


def _get_top_xp(guild_id: int, limit: int = 10):
    return _db_fetchall(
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
    _db_execute(
        "DELETE FROM xp_totals WHERE guild_id = ? AND user_id = ?",
        (guild_id, user_id),
    )


async def reset_xp(guild_id: int, user_id: int):
    await asyncio.to_thread(_reset_xp, guild_id, user_id)


def _upsert_insta_post(message_id: int, channel_id: int, author_id: int, created_at: float):
    _db_execute(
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
    _db_execute("DELETE FROM insta_posts WHERE message_id = ?", (int(message_id),))
    _db_execute("DELETE FROM insta_likes WHERE message_id = ?", (int(message_id),))
    _db_execute("DELETE FROM insta_comments WHERE message_id = ?", (int(message_id),))


async def delete_insta_post(message_id: int):
    await asyncio.to_thread(_delete_insta_post, message_id)


def _get_insta_post_author(message_id: int):
    row = _db_fetchone(
        "SELECT author_id FROM insta_posts WHERE message_id = ?",
        (int(message_id),),
    )
    return int(row[0]) if row else None


async def get_insta_post_author(message_id: int):
    return await asyncio.to_thread(_get_insta_post_author, message_id)


def _toggle_insta_like(message_id: int, user_id: int, created_at: float) -> bool:
    existing = _db_fetchone(
        "SELECT 1 FROM insta_likes WHERE message_id = ? AND user_id = ?",
        (int(message_id), int(user_id)),
    )
    if existing:
        _db_execute(
            "DELETE FROM insta_likes WHERE message_id = ? AND user_id = ?",
            (int(message_id), int(user_id)),
        )
        return False
    _db_execute(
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
    row = _db_fetchone(
        "SELECT COUNT(1) FROM insta_likes WHERE message_id = ?",
        (int(message_id),),
    )
    return int(row[0]) if row else 0


async def get_insta_like_count(message_id: int) -> int:
    return await asyncio.to_thread(_get_insta_like_count, message_id)


def _get_insta_comment_count(message_id: int) -> int:
    row = _db_fetchone(
        "SELECT COUNT(1) FROM insta_comments WHERE message_id = ?",
        (int(message_id),),
    )
    return int(row[0]) if row else 0


async def get_insta_comment_count(message_id: int) -> int:
    return await asyncio.to_thread(_get_insta_comment_count, message_id)


def _add_insta_comment(message_id: int, user_id: int, content: str, created_at: float):
    _db_execute(
        """
        INSERT INTO insta_comments (message_id, user_id, content, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (int(message_id), int(user_id), str(content), float(created_at)),
    )


async def add_insta_comment(message_id: int, user_id: int, content: str, created_at: float):
    await asyncio.to_thread(_add_insta_comment, message_id, user_id, content, created_at)


def _get_insta_comments(message_id: int, limit: int = 15):
    rows = _db_fetchall(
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


def _get_insta_like_users(message_id: int, limit: int = 25):
    rows = _db_fetchall(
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
