"""
Guild Configuration Repository

Manages persistent storage and caching of guild configurations.
Provides CRUD operations for guild settings and custom embeds.

Features:
    - Thread-safe guild config caching with TTL eviction
    - Database-backed persistence with automatic table initialization
    - Comprehensive normalization and validation of config values
    - Async/sync wrapper pairs for DB operations
"""

import asyncio
import json
import threading
import time
from typing import Any

import config
from db import database
from db.config_utils import (
    _clamp_int,
    _coerce_bool,
    _coerce_float,
    _coerce_int,
    _deserialize_json_dict,
    _deserialize_json_list,
    _normalize_command_role_ids,
    _normalize_command_names,
    _normalize_label_list,
    _normalize_role_delete_action,
    _normalize_digit_emoji_ids,
    _normalize_hhmm,
    _normalize_ids,
    _normalize_modules,
    _sql_literal,
)
from db.models import GuildConfig

# Cache configuration
CACHE_TTL_SECONDS: int = 60
_cache: dict[int, tuple[GuildConfig, float]] = {}
_cache_lock = threading.Lock()

# ============================================================================
# TABLE SCHEMA HELPERS
# ============================================================================


def _normalize_columns(columns: list[tuple[str, str, Any]]) -> list[tuple[str, str]]:
    """Convert column definitions to SQL-compatible format.
    
    Args:
        columns: List of (name, sql_type, default_value) tuples.
        
    Returns:
        List of (name, sql_definition) tuples with defaults included if present.
    """
    normalized = []
    for name, sql_type, default in columns:
        if default is None:
            definition = f"{name} {sql_type}"
        else:
            definition = f"{name} {sql_type} DEFAULT {_sql_literal(default)}"
        normalized.append((name, definition))
    return normalized


def _normalize_guild_id(value: int | str) -> int:
    """Convert value to normalized guild ID (int).
    
    Args:
        value: Guild ID as int or string.
        
    Returns:
        Guild ID as int.
    """
    return int(value)


def init_guild_config_table() -> None:
    """Initialize the guild_configs table with all required columns.
    
    Creates the table if it doesn't exist, and adds any missing columns 
    from the current schema definition. Performs schema evolution by checking
    existing columns and adding new ones via ALTER TABLE if needed.
    """
    columns = [
        ("guild_id", "INTEGER PRIMARY KEY", None),
        ("prefix", "TEXT NOT NULL", config.DEFAULT_PREFIX),
        ("language", "TEXT NOT NULL", config.DEFAULT_LANGUAGE),
        ("log_channel_id", "INTEGER NOT NULL", config.DEFAULT_LOG_CHANNEL_ID),
        ("command_channel_id", "INTEGER NOT NULL", config.DEFAULT_COMMAND_CHANNEL_ID),
        ("welcome_channel_id", "INTEGER NOT NULL", config.DEFAULT_WELCOME_CHANNEL_ID),
        ("rules_channel_id", "INTEGER NOT NULL", config.DEFAULT_RULES_CHANNEL_ID),
        ("booster_channel_id", "INTEGER NOT NULL", config.DEFAULT_BOOSTER_CHANNEL_ID),
        ("influencer_channel_id", "INTEGER NOT NULL", config.DEFAULT_INFLUENCER_CHANNEL_ID),
        (
            "notifications_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_NOTIFICATIONS_CHANNEL_ID,
        ),
        (
            "notifications_role_id",
            "INTEGER NOT NULL",
            config.DEFAULT_NOTIFICATIONS_ROLE_ID,
        ),
        ("vip_role_ids", "TEXT NOT NULL", config.DEFAULT_VIP_ROLE_IDS),
        ("vip_settings", "TEXT NOT NULL", config.DEFAULT_VIP_SETTINGS),
        ("shawty_role_id", "INTEGER NOT NULL", config.DEFAULT_SHAWTY_ROLE_ID),
        ("vip_call_limit", "INTEGER NOT NULL", config.DEFAULT_VIP_CALL_LIMIT),
        ("rules_embed_text", "TEXT NOT NULL", config.DEFAULT_RULES_EMBED_TEXT),
        ("rules_embed_image_url", "TEXT NOT NULL", config.DEFAULT_RULES_EMBED_IMAGE_URL),
        ("booster_embed_text", "TEXT NOT NULL", config.DEFAULT_BOOSTER_EMBED_TEXT),
        ("booster_embed_image_url", "TEXT NOT NULL", config.DEFAULT_BOOSTER_EMBED_IMAGE_URL),
        ("influencer_embed_text", "TEXT NOT NULL", config.DEFAULT_INFLUENCER_EMBED_TEXT),
        ("influencer_embed_image_url", "TEXT NOT NULL", config.DEFAULT_INFLUENCER_EMBED_IMAGE_URL),
        (
            "notifications_embed_text",
            "TEXT NOT NULL",
            config.DEFAULT_NOTIFICATIONS_EMBED_TEXT,
        ),
        (
            "notifications_embed_image_url",
            "TEXT NOT NULL",
            config.DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL,
        ),
        ("castigo_role_id", "INTEGER NOT NULL", config.DEFAULT_CASTIGO_ROLE_ID),
        ("muted_role_id", "INTEGER NOT NULL", config.DEFAULT_MUTED_ROLE_ID),
        ("log_category_id", "INTEGER NOT NULL", config.DEFAULT_LOG_CATEGORY_ID),
        ("welcome_delete_seconds", "INTEGER NOT NULL", config.DEFAULT_WELCOME_DELETE_SECONDS),
        ("command_delete_seconds", "INTEGER NOT NULL", config.DEFAULT_COMMAND_DELETE_SECONDS),
        ("default_timeout_minutes", "INTEGER NOT NULL", config.DEFAULT_DEFAULT_TIMEOUT_MINUTES),
        ("admin_user_ids", "TEXT NOT NULL", config.DEFAULT_ADMIN_USER_IDS),
        ("admin_role_ids", "TEXT NOT NULL", config.DEFAULT_ADMIN_ROLE_IDS),
        ("enabled_modules", "TEXT NOT NULL", config.DEFAULT_ENABLED_MODULES),
        ("welcome_message_text", "TEXT NOT NULL", config.DEFAULT_WELCOME_MESSAGE_TEXT),
        ("welcome_message_prefix", "TEXT NOT NULL", config.DEFAULT_WELCOME_MESSAGE_PREFIX),
        ("invites_fetch_cooldown_seconds", "INTEGER NOT NULL", config.DEFAULT_INVITES_FETCH_COOLDOWN_SECONDS),
        ("audit_log_cache_seconds", "INTEGER NOT NULL", config.DEFAULT_AUDIT_LOG_CACHE_SECONDS),
        ("channel_audit_cache_seconds", "INTEGER NOT NULL", config.DEFAULT_CHANNEL_AUDIT_CACHE_SECONDS),
        ("voice_audit_delay_seconds", "INTEGER NOT NULL", config.DEFAULT_VOICE_AUDIT_DELAY_SECONDS),
        ("voice_audit_max_age_seconds", "INTEGER NOT NULL", config.DEFAULT_VOICE_AUDIT_MAX_AGE_SECONDS),
        ("voice_audit_strict", "INTEGER NOT NULL", config.DEFAULT_VOICE_AUDIT_STRICT),
        (
            "voice_audit_allow_multi_disconnect",
            "INTEGER NOT NULL",
            config.DEFAULT_VOICE_AUDIT_ALLOW_MULTI_DISCONNECT,
        ),
        ("voice_call_min_seconds", "INTEGER NOT NULL", config.DEFAULT_VOICE_CALL_MIN_SECONDS),
        ("clear_purge_limit", "INTEGER NOT NULL", config.DEFAULT_CLEAR_PURGE_LIMIT),
        ("clear_purge_batch_size", "INTEGER NOT NULL", config.DEFAULT_CLEAR_PURGE_BATCH_SIZE),
        (
            "clear_purge_batch_delay_seconds",
            "INTEGER NOT NULL",
            config.DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS,
        ),
        ("call_time_delete_seconds", "INTEGER NOT NULL", config.DEFAULT_CALL_TIME_DELETE_SECONDS),
        ("top_call_delete_seconds", "INTEGER NOT NULL", config.DEFAULT_TOP_CALL_DELETE_SECONDS),
        ("insta_boys_channel_id", "INTEGER NOT NULL", config.DEFAULT_INSTA_BOYS_CHANNEL_ID),
        ("insta_girls_channel_id", "INTEGER NOT NULL", config.DEFAULT_INSTA_GIRLS_CHANNEL_ID),
        ("insta_reaction_emoji_ids", "TEXT NOT NULL", config.DEFAULT_INSTA_REACTION_EMOJI_IDS),
        ("insta_reaction_delay_seconds", "REAL NOT NULL", config.DEFAULT_INSTA_REACTION_DELAY_SECONDS),
        (
            "insta_reaction_min_interval_seconds",
            "INTEGER NOT NULL",
            config.DEFAULT_INSTA_REACTION_MIN_INTERVAL_SECONDS,
        ),
        ("insta_reaction_cache_max", "INTEGER NOT NULL", config.DEFAULT_INSTA_REACTION_CACHE_MAX),
        ("member_topic_channel_id", "INTEGER NOT NULL", config.DEFAULT_MEMBER_TOPIC_CHANNEL_ID),
        ("member_topic_template", "TEXT NOT NULL", config.DEFAULT_MEMBER_TOPIC_TEMPLATE),
        ("member_topic_cooldown_seconds", "INTEGER NOT NULL", config.DEFAULT_MEMBER_TOPIC_COOLDOWN_SECONDS),
        ("member_topic_use_emoji", "INTEGER NOT NULL", config.DEFAULT_MEMBER_TOPIC_USE_EMOJI),
        ("member_topic_digit_emoji_ids", "TEXT NOT NULL", config.DEFAULT_MEMBER_TOPIC_DIGIT_EMOJI_IDS),
        ("support_form_channel_id", "INTEGER NOT NULL", config.DEFAULT_SUPPORT_FORM_CHANNEL_ID),
        ("support_ticket_channel_id", "INTEGER NOT NULL", config.DEFAULT_SUPPORT_TICKET_CHANNEL_ID),
        ("support_ticket_log_channel_id", "INTEGER NOT NULL", config.DEFAULT_SUPPORT_TICKET_LOG_CHANNEL_ID),
        (
            "insta_verification_form_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_FORM_CHANNEL_ID,
        ),
        (
            "insta_verification_ticket_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_TICKET_CHANNEL_ID,
        ),
        (
            "insta_verification_log_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_LOG_CHANNEL_ID,
        ),
        ("support_embed_text", "TEXT NOT NULL", config.DEFAULT_SUPPORT_EMBED_TEXT),
        ("support_embed_image_url", "TEXT NOT NULL", config.DEFAULT_SUPPORT_EMBED_IMAGE_URL),
        (
            "insta_verification_embed_text",
            "TEXT NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_EMBED_TEXT,
        ),
        (
            "insta_verification_embed_image_url",
            "TEXT NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL,
        ),
        ("support_staff_role_ids", "TEXT NOT NULL", config.DEFAULT_SUPPORT_STAFF_ROLE_IDS),
        (
            "insta_verification_staff_role_ids",
            "TEXT NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_STAFF_ROLE_IDS,
        ),
        ("support_types", "TEXT NOT NULL", config.DEFAULT_SUPPORT_TYPES),
        ("anti_spam_enabled", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_ENABLED),
        ("anti_spam_message_limit", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_MESSAGE_LIMIT),
        ("anti_spam_window_seconds", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_WINDOW_SECONDS),
        ("anti_spam_timeout_minutes", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES),
        ("anti_spam_delete_messages", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_DELETE_MESSAGES),
        ("anti_spam_log", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_LOG),
        ("anti_crash_enabled", "INTEGER NOT NULL", config.DEFAULT_ANTI_CRASH_ENABLED),
        ("anti_crash_log", "INTEGER NOT NULL", config.DEFAULT_ANTI_CRASH_LOG),
        (
            "anti_role_delete_enabled",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_ROLE_DELETE_ENABLED,
        ),
        (
            "anti_role_delete_limit",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_ROLE_DELETE_LIMIT,
        ),
        (
            "anti_role_delete_window_minutes",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_ROLE_DELETE_WINDOW_MINUTES,
        ),
        (
            "anti_role_delete_log_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_ROLE_DELETE_LOG_CHANNEL_ID,
        ),
        (
            "anti_role_delete_action",
            "TEXT NOT NULL",
            config.DEFAULT_ANTI_ROLE_DELETE_ACTION,
        ),
        ("anti_kick_enabled", "INTEGER NOT NULL", config.DEFAULT_ANTI_KICK_ENABLED),
        ("anti_kick_limit", "INTEGER NOT NULL", config.DEFAULT_ANTI_KICK_LIMIT),
        (
            "anti_kick_window_minutes",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_KICK_WINDOW_MINUTES,
        ),
        (
            "anti_kick_log_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_KICK_LOG_CHANNEL_ID,
        ),
        ("anti_kick_action", "TEXT NOT NULL", config.DEFAULT_ANTI_KICK_ACTION),
        ("anti_ban_enabled", "INTEGER NOT NULL", config.DEFAULT_ANTI_BAN_ENABLED),
        ("anti_ban_limit", "INTEGER NOT NULL", config.DEFAULT_ANTI_BAN_LIMIT),
        (
            "anti_ban_window_minutes",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_BAN_WINDOW_MINUTES,
        ),
        (
            "anti_ban_log_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_BAN_LOG_CHANNEL_ID,
        ),
        ("anti_ban_action", "TEXT NOT NULL", config.DEFAULT_ANTI_BAN_ACTION),
        (
            "anti_channel_delete_enabled",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_CHANNEL_DELETE_ENABLED,
        ),
        (
            "anti_channel_delete_limit",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_CHANNEL_DELETE_LIMIT,
        ),
        (
            "anti_channel_delete_window_minutes",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_CHANNEL_DELETE_WINDOW_MINUTES,
        ),
        (
            "anti_channel_delete_log_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_CHANNEL_DELETE_LOG_CHANNEL_ID,
        ),
        (
            "anti_channel_delete_action",
            "TEXT NOT NULL",
            config.DEFAULT_ANTI_CHANNEL_DELETE_ACTION,
        ),
        ("min_account_age_enabled", "INTEGER NOT NULL", config.DEFAULT_MIN_ACCOUNT_AGE_ENABLED),
        ("min_account_age_days", "INTEGER NOT NULL", config.DEFAULT_MIN_ACCOUNT_AGE_DAYS),
        ("xp_enabled", "INTEGER NOT NULL", config.DEFAULT_XP_ENABLED),
        ("xp_message_points", "INTEGER NOT NULL", config.DEFAULT_XP_MESSAGE_POINTS),
        ("xp_message_batch_size", "INTEGER NOT NULL", config.DEFAULT_XP_MESSAGE_BATCH_SIZE),
        ("xp_message_batch_points", "INTEGER NOT NULL", config.DEFAULT_XP_MESSAGE_BATCH_POINTS),
        (
            "xp_message_cooldown_seconds",
            "INTEGER NOT NULL",
            config.DEFAULT_XP_MESSAGE_COOLDOWN_SECONDS,
        ),
        (
            "xp_voice_points_per_hour",
            "INTEGER NOT NULL",
            config.DEFAULT_XP_VOICE_POINTS_PER_HOUR,
        ),
        (
            "voice_chat_cleanup_enabled",
            "INTEGER NOT NULL",
            config.DEFAULT_VOICE_CHAT_CLEANUP_ENABLED,
        ),
        (
            "voice_chat_cleanup_time",
            "TEXT NOT NULL",
            config.DEFAULT_VOICE_CHAT_CLEANUP_TIME,
        ),
        (
            "slash_enabled_commands",
            "TEXT NOT NULL",
            config.DEFAULT_SLASH_ENABLED_COMMANDS,
        ),
        ("command_role_ids", "TEXT NOT NULL", config.DEFAULT_COMMAND_ROLE_IDS),
    ]
    normalized = _normalize_columns(columns)
    column_defs = [definition for _, definition in normalized]
    database.execute(
        f"""
        CREATE TABLE IF NOT EXISTS guild_configs (
            {", ".join(column_defs)}
        )
        """
    )
    existing = {row[1] for row in database.fetchall("PRAGMA table_info(guild_configs)")}
    for name, definition in normalized:
        if name in existing:
            continue
        database.execute(f"ALTER TABLE guild_configs ADD COLUMN {definition}")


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
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_custom_embeds_guild ON custom_embeds (guild_id)"
    )
    existing = {row[1] for row in database.fetchall("PRAGMA table_info(custom_embeds)")}
    if "color" not in existing:
        database.execute("ALTER TABLE custom_embeds ADD COLUMN color TEXT NOT NULL DEFAULT ''")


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
        SELECT id, name, channel_id, description, image_url, color
        FROM custom_embeds
        WHERE guild_id = ?
        ORDER BY name COLLATE NOCASE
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
        SELECT id, name, channel_id, description, image_url, color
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
    database.execute(
        """
        INSERT INTO custom_embeds (
            guild_id, name, channel_id, description, image_url, color, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _normalize_guild_id(guild_id),
            str(name),
            int(channel_id),
            str(description),
            str(image_url),
            str(color),
            float(now),
            float(now),
        ),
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




# ============================================================================
# GUILD CONFIG BUILDING AND MAPPING
# ============================================================================


def _build_default_config(guild_id: int) -> GuildConfig:
    """Build a GuildConfig object with all default values from config module.
    
    Args:
        guild_id: Discord guild ID to create config for.
        
    Returns:
        GuildConfig dataclass instance with all fields set to defaults.
        This is used as fallback when no stored config exists for a guild.
    """
    return GuildConfig(
        guild_id=guild_id,
        prefix=config.DEFAULT_PREFIX,
        language=config.DEFAULT_LANGUAGE,
        log_channel_id=config.DEFAULT_LOG_CHANNEL_ID,
        command_channel_id=config.DEFAULT_COMMAND_CHANNEL_ID,
        welcome_channel_id=config.DEFAULT_WELCOME_CHANNEL_ID,
        rules_channel_id=config.DEFAULT_RULES_CHANNEL_ID,
        booster_channel_id=config.DEFAULT_BOOSTER_CHANNEL_ID,
        influencer_channel_id=config.DEFAULT_INFLUENCER_CHANNEL_ID,
        notifications_channel_id=config.DEFAULT_NOTIFICATIONS_CHANNEL_ID,
        notifications_role_id=config.DEFAULT_NOTIFICATIONS_ROLE_ID,
        vip_role_ids=_normalize_ids(config.DEFAULT_VIP_ROLE_IDS),
        vip_settings=_deserialize_json_dict(config.DEFAULT_VIP_SETTINGS, {}),
        shawty_role_id=_coerce_int(config.DEFAULT_SHAWTY_ROLE_ID, 0),
        vip_call_limit=_coerce_int(config.DEFAULT_VIP_CALL_LIMIT, 1),
        rules_embed_text=str(config.DEFAULT_RULES_EMBED_TEXT or "").strip(),
        rules_embed_image_url=str(config.DEFAULT_RULES_EMBED_IMAGE_URL or "").strip(),
        booster_embed_text=str(config.DEFAULT_BOOSTER_EMBED_TEXT or "").strip(),
        booster_embed_image_url=str(config.DEFAULT_BOOSTER_EMBED_IMAGE_URL or "").strip(),
        influencer_embed_text=str(config.DEFAULT_INFLUENCER_EMBED_TEXT or "").strip(),
        influencer_embed_image_url=str(config.DEFAULT_INFLUENCER_EMBED_IMAGE_URL or "").strip(),
        notifications_embed_text=str(config.DEFAULT_NOTIFICATIONS_EMBED_TEXT or "").strip(),
        notifications_embed_image_url=str(config.DEFAULT_NOTIFICATIONS_EMBED_IMAGE_URL or "").strip(),
        castigo_role_id=config.DEFAULT_CASTIGO_ROLE_ID,
        muted_role_id=config.DEFAULT_MUTED_ROLE_ID,
        log_category_id=config.DEFAULT_LOG_CATEGORY_ID,
        welcome_delete_seconds=config.DEFAULT_WELCOME_DELETE_SECONDS,
        command_delete_seconds=config.DEFAULT_COMMAND_DELETE_SECONDS,
        default_timeout_minutes=config.DEFAULT_DEFAULT_TIMEOUT_MINUTES,
        admin_user_ids=_normalize_ids(config.DEFAULT_ADMIN_USER_IDS),
        admin_role_ids=_normalize_ids(config.DEFAULT_ADMIN_ROLE_IDS),
        enabled_modules=_normalize_modules(config.DEFAULT_ENABLED_MODULES, default_to_all=True),
        welcome_message_text=str(config.DEFAULT_WELCOME_MESSAGE_TEXT or "").strip()
        or "Bem Vindo(a) a TDW",
        welcome_message_prefix=str(config.DEFAULT_WELCOME_MESSAGE_PREFIX or "").strip(),
        invites_fetch_cooldown_seconds=config.DEFAULT_INVITES_FETCH_COOLDOWN_SECONDS,
        audit_log_cache_seconds=config.DEFAULT_AUDIT_LOG_CACHE_SECONDS,
        channel_audit_cache_seconds=config.DEFAULT_CHANNEL_AUDIT_CACHE_SECONDS,
        voice_audit_delay_seconds=config.DEFAULT_VOICE_AUDIT_DELAY_SECONDS,
        voice_audit_max_age_seconds=config.DEFAULT_VOICE_AUDIT_MAX_AGE_SECONDS,
        voice_audit_strict=_coerce_bool(config.DEFAULT_VOICE_AUDIT_STRICT, False),
        voice_audit_allow_multi_disconnect=_coerce_bool(
            config.DEFAULT_VOICE_AUDIT_ALLOW_MULTI_DISCONNECT, True
        ),
        voice_call_min_seconds=config.DEFAULT_VOICE_CALL_MIN_SECONDS,
        clear_purge_limit=config.DEFAULT_CLEAR_PURGE_LIMIT,
        clear_purge_batch_size=config.DEFAULT_CLEAR_PURGE_BATCH_SIZE,
        clear_purge_batch_delay_seconds=config.DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS,
        call_time_delete_seconds=config.DEFAULT_CALL_TIME_DELETE_SECONDS,
        top_call_delete_seconds=config.DEFAULT_TOP_CALL_DELETE_SECONDS,
        insta_boys_channel_id=config.DEFAULT_INSTA_BOYS_CHANNEL_ID,
        insta_girls_channel_id=config.DEFAULT_INSTA_GIRLS_CHANNEL_ID,
        insta_reaction_emoji_ids=_normalize_ids(config.DEFAULT_INSTA_REACTION_EMOJI_IDS),
        insta_reaction_delay_seconds=_coerce_float(
            config.DEFAULT_INSTA_REACTION_DELAY_SECONDS, 0.0
        ),
        insta_reaction_min_interval_seconds=config.DEFAULT_INSTA_REACTION_MIN_INTERVAL_SECONDS,
        insta_reaction_cache_max=config.DEFAULT_INSTA_REACTION_CACHE_MAX,
        member_topic_channel_id=config.DEFAULT_MEMBER_TOPIC_CHANNEL_ID,
        member_topic_template=str(config.DEFAULT_MEMBER_TOPIC_TEMPLATE or "").strip()
        or "MEMBROS TDW: {count}",
        member_topic_cooldown_seconds=config.DEFAULT_MEMBER_TOPIC_COOLDOWN_SECONDS,
        member_topic_use_emoji=_coerce_bool(config.DEFAULT_MEMBER_TOPIC_USE_EMOJI, True),
        member_topic_digit_emoji_ids=_normalize_digit_emoji_ids(
            config.DEFAULT_MEMBER_TOPIC_DIGIT_EMOJI_IDS
        ),
        support_form_channel_id=_coerce_int(config.DEFAULT_SUPPORT_FORM_CHANNEL_ID, 0),
        support_ticket_channel_id=_coerce_int(config.DEFAULT_SUPPORT_TICKET_CHANNEL_ID, 0),
        support_ticket_log_channel_id=_coerce_int(
            config.DEFAULT_SUPPORT_TICKET_LOG_CHANNEL_ID, 0
        ),
        insta_verification_form_channel_id=_coerce_int(
            config.DEFAULT_INSTA_VERIFICATION_FORM_CHANNEL_ID, 0
        ),
        insta_verification_ticket_channel_id=_coerce_int(
            config.DEFAULT_INSTA_VERIFICATION_TICKET_CHANNEL_ID, 0
        ),
        insta_verification_log_channel_id=_coerce_int(
            config.DEFAULT_INSTA_VERIFICATION_LOG_CHANNEL_ID, 0
        ),
        support_embed_text=str(config.DEFAULT_SUPPORT_EMBED_TEXT or "").strip(),
        support_embed_image_url=str(config.DEFAULT_SUPPORT_EMBED_IMAGE_URL or "").strip(),
        insta_verification_embed_text=str(
            config.DEFAULT_INSTA_VERIFICATION_EMBED_TEXT or ""
        ).strip(),
        insta_verification_embed_image_url=str(
            config.DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL or ""
        ).strip(),
        support_staff_role_ids=_normalize_ids(config.DEFAULT_SUPPORT_STAFF_ROLE_IDS),
        insta_verification_staff_role_ids=_normalize_ids(
            config.DEFAULT_INSTA_VERIFICATION_STAFF_ROLE_IDS
        ),
        support_types=_normalize_label_list(config.DEFAULT_SUPPORT_TYPES),
        anti_spam_enabled=_coerce_bool(config.DEFAULT_ANTI_SPAM_ENABLED, True),
        anti_spam_message_limit=config.DEFAULT_ANTI_SPAM_MESSAGE_LIMIT,
        anti_spam_window_seconds=config.DEFAULT_ANTI_SPAM_WINDOW_SECONDS,
        anti_spam_timeout_minutes=config.DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES,
        anti_spam_delete_messages=_coerce_bool(config.DEFAULT_ANTI_SPAM_DELETE_MESSAGES, True),
        anti_spam_log=_coerce_bool(config.DEFAULT_ANTI_SPAM_LOG, True),
        anti_crash_enabled=_coerce_bool(config.DEFAULT_ANTI_CRASH_ENABLED, True),
        anti_crash_log=_coerce_bool(config.DEFAULT_ANTI_CRASH_LOG, True),
        anti_role_delete_enabled=_coerce_bool(
            config.DEFAULT_ANTI_ROLE_DELETE_ENABLED, False
        ),
        anti_role_delete_limit=_coerce_int(config.DEFAULT_ANTI_ROLE_DELETE_LIMIT, 3),
        anti_role_delete_window_minutes=_coerce_int(
            config.DEFAULT_ANTI_ROLE_DELETE_WINDOW_MINUTES, 1
        ),
        anti_role_delete_log_channel_id=_coerce_int(
            config.DEFAULT_ANTI_ROLE_DELETE_LOG_CHANNEL_ID, 0
        ),
        anti_role_delete_action=_normalize_role_delete_action(
            config.DEFAULT_ANTI_ROLE_DELETE_ACTION, "remove_roles"
        ),
        anti_kick_enabled=_coerce_bool(config.DEFAULT_ANTI_KICK_ENABLED, False),
        anti_kick_limit=_coerce_int(config.DEFAULT_ANTI_KICK_LIMIT, 3),
        anti_kick_window_minutes=_coerce_int(config.DEFAULT_ANTI_KICK_WINDOW_MINUTES, 1),
        anti_kick_log_channel_id=_coerce_int(config.DEFAULT_ANTI_KICK_LOG_CHANNEL_ID, 0),
        anti_kick_action=_normalize_role_delete_action(
            config.DEFAULT_ANTI_KICK_ACTION, "remove_roles"
        ),
        anti_ban_enabled=_coerce_bool(config.DEFAULT_ANTI_BAN_ENABLED, False),
        anti_ban_limit=_coerce_int(config.DEFAULT_ANTI_BAN_LIMIT, 3),
        anti_ban_window_minutes=_coerce_int(config.DEFAULT_ANTI_BAN_WINDOW_MINUTES, 1),
        anti_ban_log_channel_id=_coerce_int(config.DEFAULT_ANTI_BAN_LOG_CHANNEL_ID, 0),
        anti_ban_action=_normalize_role_delete_action(
            config.DEFAULT_ANTI_BAN_ACTION, "remove_roles"
        ),
        anti_channel_delete_enabled=_coerce_bool(
            config.DEFAULT_ANTI_CHANNEL_DELETE_ENABLED, False
        ),
        anti_channel_delete_limit=_coerce_int(config.DEFAULT_ANTI_CHANNEL_DELETE_LIMIT, 3),
        anti_channel_delete_window_minutes=_coerce_int(
            config.DEFAULT_ANTI_CHANNEL_DELETE_WINDOW_MINUTES, 1
        ),
        anti_channel_delete_log_channel_id=_coerce_int(
            config.DEFAULT_ANTI_CHANNEL_DELETE_LOG_CHANNEL_ID, 0
        ),
        anti_channel_delete_action=_normalize_role_delete_action(
            config.DEFAULT_ANTI_CHANNEL_DELETE_ACTION, "remove_roles"
        ),
        min_account_age_enabled=_coerce_bool(config.DEFAULT_MIN_ACCOUNT_AGE_ENABLED, False),
        min_account_age_days=_coerce_int(config.DEFAULT_MIN_ACCOUNT_AGE_DAYS, 0),
        xp_enabled=_coerce_bool(config.DEFAULT_XP_ENABLED, False),
        xp_message_points=_coerce_int(config.DEFAULT_XP_MESSAGE_POINTS, 5),
        xp_message_batch_size=_coerce_int(config.DEFAULT_XP_MESSAGE_BATCH_SIZE, 5),
        xp_message_batch_points=_coerce_int(config.DEFAULT_XP_MESSAGE_BATCH_POINTS, 10),
        xp_message_cooldown_seconds=_coerce_int(
            config.DEFAULT_XP_MESSAGE_COOLDOWN_SECONDS, 30
        ),
        xp_voice_points_per_hour=_coerce_int(
            config.DEFAULT_XP_VOICE_POINTS_PER_HOUR, 60
        ),
        voice_chat_cleanup_enabled=_coerce_bool(
            config.DEFAULT_VOICE_CHAT_CLEANUP_ENABLED, False
        ),
        voice_chat_cleanup_time=_normalize_hhmm(
            config.DEFAULT_VOICE_CHAT_CLEANUP_TIME, "03:00"
        ),
        slash_enabled_commands=_normalize_command_names(
            config.DEFAULT_SLASH_ENABLED_COMMANDS
        ),
        command_role_ids=_normalize_command_role_ids(config.DEFAULT_COMMAND_ROLE_IDS),
    )


def _row_to_config(row: tuple) -> GuildConfig:
    """Convert a database row to a GuildConfig dataclass instance.
    
    Unpacks all 115+ database fields and applies normalization/coercion
    to ensure correct types and ranges. Deserializes JSON fields and
    applies defaults where needed.
    
    Args:
        row: Database row tuple from guild_configs table.
        
    Returns:
        Fully initialized and validated GuildConfig instance.
    """
    (
        guild_id,
        prefix,
        language,
        log_channel_id,
        command_channel_id,
        welcome_channel_id,
        rules_channel_id,
        booster_channel_id,
        influencer_channel_id,
        notifications_channel_id,
        notifications_role_id,
        vip_role_ids,
        vip_settings,
        shawty_role_id,
        vip_call_limit,
        rules_embed_text,
        rules_embed_image_url,
        booster_embed_text,
        booster_embed_image_url,
        influencer_embed_text,
        influencer_embed_image_url,
        notifications_embed_text,
        notifications_embed_image_url,
        castigo_role_id,
        muted_role_id,
        log_category_id,
        welcome_delete_seconds,
        command_delete_seconds,
        default_timeout_minutes,
        admin_user_ids,
        admin_role_ids,
        enabled_modules,
        welcome_message_text,
        welcome_message_prefix,
        invites_fetch_cooldown_seconds,
        audit_log_cache_seconds,
        channel_audit_cache_seconds,
        voice_audit_delay_seconds,
        voice_audit_max_age_seconds,
        voice_audit_strict,
        voice_audit_allow_multi_disconnect,
        voice_call_min_seconds,
        clear_purge_limit,
        clear_purge_batch_size,
        clear_purge_batch_delay_seconds,
        call_time_delete_seconds,
        top_call_delete_seconds,
        insta_boys_channel_id,
        insta_girls_channel_id,
        insta_reaction_emoji_ids,
        insta_reaction_delay_seconds,
        insta_reaction_min_interval_seconds,
        insta_reaction_cache_max,
        member_topic_channel_id,
        member_topic_template,
        member_topic_cooldown_seconds,
        member_topic_use_emoji,
        member_topic_digit_emoji_ids,
        support_form_channel_id,
        support_ticket_channel_id,
        support_ticket_log_channel_id,
        insta_verification_form_channel_id,
        insta_verification_ticket_channel_id,
        insta_verification_log_channel_id,
        support_embed_text,
        support_embed_image_url,
        insta_verification_embed_text,
        insta_verification_embed_image_url,
        support_staff_role_ids,
        insta_verification_staff_role_ids,
        support_types,
        anti_spam_enabled,
        anti_spam_message_limit,
        anti_spam_window_seconds,
        anti_spam_timeout_minutes,
        anti_spam_delete_messages,
        anti_spam_log,
        anti_crash_enabled,
        anti_crash_log,
        anti_role_delete_enabled,
        anti_role_delete_limit,
        anti_role_delete_window_minutes,
        anti_role_delete_log_channel_id,
        anti_role_delete_action,
        anti_kick_enabled,
        anti_kick_limit,
        anti_kick_window_minutes,
        anti_kick_log_channel_id,
        anti_kick_action,
        anti_ban_enabled,
        anti_ban_limit,
        anti_ban_window_minutes,
        anti_ban_log_channel_id,
        anti_ban_action,
        anti_channel_delete_enabled,
        anti_channel_delete_limit,
        anti_channel_delete_window_minutes,
        anti_channel_delete_log_channel_id,
        anti_channel_delete_action,
        min_account_age_enabled,
        min_account_age_days,
        xp_enabled,
        xp_message_points,
        xp_message_batch_size,
        xp_message_batch_points,
        xp_message_cooldown_seconds,
        xp_voice_points_per_hour,
        voice_chat_cleanup_enabled,
        voice_chat_cleanup_time,
        slash_enabled_commands,
        command_role_ids,
    ) = row
    config_obj = GuildConfig(
        guild_id=int(guild_id),
        prefix=str(prefix),
        language=str(language),
        log_channel_id=_coerce_int(log_channel_id, 0),
        command_channel_id=_coerce_int(command_channel_id, 0),
        welcome_channel_id=_coerce_int(welcome_channel_id, 0),
        rules_channel_id=_coerce_int(rules_channel_id, 0),
        booster_channel_id=_coerce_int(booster_channel_id, 0),
        influencer_channel_id=_coerce_int(influencer_channel_id, 0),
        notifications_channel_id=_coerce_int(notifications_channel_id, 0),
        notifications_role_id=_coerce_int(notifications_role_id, 0),
        vip_role_ids=_normalize_ids(_deserialize_json_list(vip_role_ids, [])),
        vip_settings=_deserialize_json_dict(vip_settings, {}),
        shawty_role_id=_coerce_int(shawty_role_id, 0),
        vip_call_limit=_coerce_int(vip_call_limit, 1),
        rules_embed_text=str(rules_embed_text or "").strip(),
        rules_embed_image_url=str(rules_embed_image_url or "").strip(),
        booster_embed_text=str(booster_embed_text or "").strip(),
        booster_embed_image_url=str(booster_embed_image_url or "").strip(),
        influencer_embed_text=str(influencer_embed_text or "").strip(),
        influencer_embed_image_url=str(influencer_embed_image_url or "").strip(),
        notifications_embed_text=str(notifications_embed_text or "").strip(),
        notifications_embed_image_url=str(notifications_embed_image_url or "").strip(),
        castigo_role_id=_coerce_int(castigo_role_id, 0),
        muted_role_id=_coerce_int(muted_role_id, 0),
        log_category_id=_coerce_int(log_category_id, 0),
        welcome_delete_seconds=_coerce_int(welcome_delete_seconds, 15),
        command_delete_seconds=_coerce_int(command_delete_seconds, 15),
        default_timeout_minutes=_coerce_int(default_timeout_minutes, 0),
        admin_user_ids=_normalize_ids(_deserialize_json_list(admin_user_ids, [])),
        admin_role_ids=_normalize_ids(_deserialize_json_list(admin_role_ids, [])),
        enabled_modules=_normalize_modules(
            _deserialize_json_list(enabled_modules, []), default_to_all=True
        ),
        welcome_message_text=str(welcome_message_text or "").strip()
        or "Bem Vindo(a) a TDW",
        welcome_message_prefix=str(welcome_message_prefix or "").strip(),
        invites_fetch_cooldown_seconds=_coerce_int(invites_fetch_cooldown_seconds, 15),
        audit_log_cache_seconds=_coerce_int(audit_log_cache_seconds, 5),
        channel_audit_cache_seconds=_coerce_int(channel_audit_cache_seconds, 10),
        voice_audit_delay_seconds=_coerce_int(voice_audit_delay_seconds, 6),
        voice_audit_max_age_seconds=_coerce_int(voice_audit_max_age_seconds, 20),
        voice_audit_strict=_coerce_bool(voice_audit_strict, False),
        voice_audit_allow_multi_disconnect=_coerce_bool(
            voice_audit_allow_multi_disconnect, True
        ),
        voice_call_min_seconds=_coerce_int(voice_call_min_seconds, 300),
        clear_purge_limit=_coerce_int(clear_purge_limit, 300),
        clear_purge_batch_size=_coerce_int(clear_purge_batch_size, 30),
        clear_purge_batch_delay_seconds=_coerce_int(clear_purge_batch_delay_seconds, 2),
        call_time_delete_seconds=_coerce_int(call_time_delete_seconds, 5),
        top_call_delete_seconds=_coerce_int(top_call_delete_seconds, 240),
        insta_boys_channel_id=_coerce_int(insta_boys_channel_id, 0),
        insta_girls_channel_id=_coerce_int(insta_girls_channel_id, 0),
        insta_reaction_emoji_ids=_normalize_ids(
            _deserialize_json_list(insta_reaction_emoji_ids, [])
        ),
        insta_reaction_delay_seconds=_coerce_float(insta_reaction_delay_seconds, 0.0),
        insta_reaction_min_interval_seconds=_coerce_int(
            insta_reaction_min_interval_seconds, 10
        ),
        insta_reaction_cache_max=_coerce_int(insta_reaction_cache_max, 2000),
        member_topic_channel_id=_coerce_int(member_topic_channel_id, 0),
        member_topic_template=str(member_topic_template or "").strip()
        or "MEMBROS TDW: {count}",
        member_topic_cooldown_seconds=_coerce_int(member_topic_cooldown_seconds, 180),
        member_topic_use_emoji=_coerce_bool(member_topic_use_emoji, True),
        member_topic_digit_emoji_ids=_normalize_digit_emoji_ids(
            _deserialize_json_dict(member_topic_digit_emoji_ids, {})
        ),
        support_form_channel_id=_coerce_int(support_form_channel_id, 0),
        support_ticket_channel_id=_coerce_int(support_ticket_channel_id, 0),
        support_ticket_log_channel_id=_coerce_int(support_ticket_log_channel_id, 0),
        insta_verification_form_channel_id=_coerce_int(
            insta_verification_form_channel_id, 0
        ),
        insta_verification_ticket_channel_id=_coerce_int(
            insta_verification_ticket_channel_id, 0
        ),
        insta_verification_log_channel_id=_coerce_int(
            insta_verification_log_channel_id, 0
        ),
        support_embed_text=str(support_embed_text or "").strip(),
        support_embed_image_url=str(support_embed_image_url or "").strip(),
        insta_verification_embed_text=str(insta_verification_embed_text or "").strip(),
        insta_verification_embed_image_url=str(
            insta_verification_embed_image_url or ""
        ).strip(),
        support_staff_role_ids=_normalize_ids(
            _deserialize_json_list(support_staff_role_ids, config.DEFAULT_SUPPORT_STAFF_ROLE_IDS)
        ),
        insta_verification_staff_role_ids=_normalize_ids(
            _deserialize_json_list(
                insta_verification_staff_role_ids,
                config.DEFAULT_INSTA_VERIFICATION_STAFF_ROLE_IDS,
            )
        ),
        support_types=_normalize_label_list(
            _deserialize_json_list(support_types, config.DEFAULT_SUPPORT_TYPES)
        ),
        anti_spam_enabled=_coerce_bool(anti_spam_enabled, True),
        anti_spam_message_limit=_coerce_int(anti_spam_message_limit, 6),
        anti_spam_window_seconds=_coerce_int(anti_spam_window_seconds, 10),
        anti_spam_timeout_minutes=_coerce_int(anti_spam_timeout_minutes, 2),
        anti_spam_delete_messages=_coerce_bool(anti_spam_delete_messages, True),
        anti_spam_log=_coerce_bool(anti_spam_log, True),
        anti_crash_enabled=_coerce_bool(anti_crash_enabled, True),
        anti_crash_log=_coerce_bool(anti_crash_log, True),
        anti_role_delete_enabled=_coerce_bool(anti_role_delete_enabled, False),
        anti_role_delete_limit=_coerce_int(anti_role_delete_limit, 3),
        anti_role_delete_window_minutes=_coerce_int(anti_role_delete_window_minutes, 1),
        anti_role_delete_log_channel_id=_coerce_int(anti_role_delete_log_channel_id, 0),
        anti_role_delete_action=_normalize_role_delete_action(
            anti_role_delete_action, "remove_roles"
        ),
        anti_kick_enabled=_coerce_bool(anti_kick_enabled, False),
        anti_kick_limit=_coerce_int(anti_kick_limit, 3),
        anti_kick_window_minutes=_coerce_int(anti_kick_window_minutes, 1),
        anti_kick_log_channel_id=_coerce_int(anti_kick_log_channel_id, 0),
        anti_kick_action=_normalize_role_delete_action(anti_kick_action, "remove_roles"),
        anti_ban_enabled=_coerce_bool(anti_ban_enabled, False),
        anti_ban_limit=_coerce_int(anti_ban_limit, 3),
        anti_ban_window_minutes=_coerce_int(anti_ban_window_minutes, 1),
        anti_ban_log_channel_id=_coerce_int(anti_ban_log_channel_id, 0),
        anti_ban_action=_normalize_role_delete_action(anti_ban_action, "remove_roles"),
        anti_channel_delete_enabled=_coerce_bool(anti_channel_delete_enabled, False),
        anti_channel_delete_limit=_coerce_int(anti_channel_delete_limit, 3),
        anti_channel_delete_window_minutes=_coerce_int(
            anti_channel_delete_window_minutes, 1
        ),
        anti_channel_delete_log_channel_id=_coerce_int(
            anti_channel_delete_log_channel_id, 0
        ),
        anti_channel_delete_action=_normalize_role_delete_action(
            anti_channel_delete_action, "remove_roles"
        ),
        min_account_age_enabled=_coerce_bool(min_account_age_enabled, False),
        min_account_age_days=_coerce_int(min_account_age_days, 0),
        xp_enabled=_coerce_bool(xp_enabled, False),
        xp_message_points=_coerce_int(xp_message_points, 5),
        xp_message_batch_size=_coerce_int(xp_message_batch_size, 5),
        xp_message_batch_points=_coerce_int(xp_message_batch_points, 10),
        xp_message_cooldown_seconds=_coerce_int(xp_message_cooldown_seconds, 30),
        xp_voice_points_per_hour=_coerce_int(xp_voice_points_per_hour, 60),
        voice_chat_cleanup_enabled=_coerce_bool(voice_chat_cleanup_enabled, False),
        voice_chat_cleanup_time=_normalize_hhmm(voice_chat_cleanup_time, "03:00"),
        slash_enabled_commands=_normalize_command_names(
            _deserialize_json_list(slash_enabled_commands, [])
        ),
        command_role_ids=_normalize_command_role_ids(
            _deserialize_json_dict(command_role_ids, {})
        ),
    )
    return config_obj


# ============================================================================
# CACHE MANAGEMENT (THREAD-SAFE TTL CACHE)
# ============================================================================


def _set_cache(config_obj: GuildConfig) -> None:
    """Store a GuildConfig in memory cache with current timestamp.
    
    Thread-safe operation using lock. Cache entry includes both the config
    object and a monotonic timestamp for TTL tracking.
    
    Args:
        config_obj: GuildConfig instance to cache.
    """
    with _cache_lock:
        _cache[_cache_key(config_obj.guild_id)] = (config_obj, time.monotonic())


def _cache_key(guild_id: int) -> int:
    """Normalize guild ID for use as cache dictionary key.
    
    Args:
        guild_id: Discord guild ID.
        
    Returns:
        Normalized guild ID (currently just int conversion).
    """
    return _normalize_guild_id(guild_id)


def _get_cached(guild_id: int) -> GuildConfig | None:
    """Retrieve a GuildConfig from cache if still valid.
    
    Checks cache TTL and evicts entry if expired. Thread-safe access.
    
    Args:
        guild_id: Discord guild ID to retrieve.
        
    Returns:
        Cached GuildConfig if found and TTL not expired, None otherwise.
    """
    key = _cache_key(guild_id)
    with _cache_lock:
        cached = _cache.get(key)
    if not cached:
        return None
    config_obj, ts = cached
    if time.monotonic() - ts <= CACHE_TTL_SECONDS:
        return config_obj
    with _cache_lock:
        _cache.pop(key, None)
    return None


def invalidate_guild_cache(guild_id: int) -> None:
    """Invalidate cached config for a guild (force DB reload on next access).
    
    Thread-safe cache eviction. Called when config is updated to ensure
    fresh data is fetched from database on next access.
    
    Args:
        guild_id: Discord guild ID to invalidate.
    """
    with _cache_lock:
        _cache.pop(_cache_key(guild_id), None)


# ============================================================================
# SYNCHRONOUS CONFIG CRUD & PERSISTENCE
# ============================================================================


def _insert_config(config_obj: GuildConfig) -> None:
    """Insert a new guild config into the database.
    
    Uses INSERT OR IGNORE to handle duplicate guild IDs safely.
    Serializes complex types to JSON before insertion.
    
    Args:
        config_obj: GuildConfig instance to persist.
    """
    database.execute(
        """
        INSERT OR IGNORE INTO guild_configs (
            guild_id,
            prefix,
            language,
            log_channel_id,
            command_channel_id,
            welcome_channel_id,
            rules_channel_id,
            booster_channel_id,
            influencer_channel_id,
            notifications_channel_id,
            notifications_role_id,
            vip_role_ids,
            vip_settings,
            shawty_role_id,
            vip_call_limit,
            rules_embed_text,
            rules_embed_image_url,
            booster_embed_text,
            booster_embed_image_url,
            influencer_embed_text,
            influencer_embed_image_url,
            notifications_embed_text,
            notifications_embed_image_url,
            castigo_role_id,
            muted_role_id,
            log_category_id,
            welcome_delete_seconds,
            command_delete_seconds,
            default_timeout_minutes,
            admin_user_ids,
            admin_role_ids,
            enabled_modules,
            welcome_message_text,
            welcome_message_prefix,
            invites_fetch_cooldown_seconds,
            audit_log_cache_seconds,
            channel_audit_cache_seconds,
            voice_audit_delay_seconds,
            voice_audit_max_age_seconds,
            voice_audit_strict,
            voice_audit_allow_multi_disconnect,
            voice_call_min_seconds,
            clear_purge_limit,
            clear_purge_batch_size,
            clear_purge_batch_delay_seconds,
            call_time_delete_seconds,
            top_call_delete_seconds,
            insta_boys_channel_id,
            insta_girls_channel_id,
            insta_reaction_emoji_ids,
            insta_reaction_delay_seconds,
            insta_reaction_min_interval_seconds,
            insta_reaction_cache_max,
            member_topic_channel_id,
            member_topic_template,
            member_topic_cooldown_seconds,
            member_topic_use_emoji,
            member_topic_digit_emoji_ids,
            support_form_channel_id,
            support_ticket_channel_id,
            support_ticket_log_channel_id,
            insta_verification_form_channel_id,
            insta_verification_ticket_channel_id,
            insta_verification_log_channel_id,
            support_embed_text,
            support_embed_image_url,
            insta_verification_embed_text,
            insta_verification_embed_image_url,
            support_staff_role_ids,
            insta_verification_staff_role_ids,
            support_types,
            anti_spam_enabled,
            anti_spam_message_limit,
            anti_spam_window_seconds,
            anti_spam_timeout_minutes,
            anti_spam_delete_messages,
            anti_spam_log,
            anti_crash_enabled,
            anti_crash_log,
            anti_role_delete_enabled,
            anti_role_delete_limit,
            anti_role_delete_window_minutes,
            anti_role_delete_log_channel_id,
            anti_role_delete_action,
            anti_kick_enabled,
            anti_kick_limit,
            anti_kick_window_minutes,
            anti_kick_log_channel_id,
            anti_kick_action,
            anti_ban_enabled,
            anti_ban_limit,
            anti_ban_window_minutes,
            anti_ban_log_channel_id,
            anti_ban_action,
            anti_channel_delete_enabled,
            anti_channel_delete_limit,
            anti_channel_delete_window_minutes,
            anti_channel_delete_log_channel_id,
            anti_channel_delete_action,
            min_account_age_enabled,
            min_account_age_days,
            xp_enabled,
            xp_message_points,
            xp_message_batch_size,
            xp_message_batch_points,
            xp_message_cooldown_seconds,
            xp_voice_points_per_hour,
            voice_chat_cleanup_enabled,
            voice_chat_cleanup_time,
            slash_enabled_commands,
            command_role_ids
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(config_obj.guild_id),
            config_obj.prefix,
            config_obj.language,
            int(config_obj.log_channel_id),
            int(config_obj.command_channel_id),
            int(config_obj.welcome_channel_id),
            int(config_obj.rules_channel_id),
            int(config_obj.booster_channel_id),
            int(config_obj.influencer_channel_id),
            int(config_obj.notifications_channel_id),
            int(config_obj.notifications_role_id),
            json.dumps(config_obj.vip_role_ids),
            json.dumps(config_obj.vip_settings),
            int(config_obj.shawty_role_id),
            int(config_obj.vip_call_limit),
            str(config_obj.rules_embed_text or ""),
            str(config_obj.rules_embed_image_url or ""),
            str(config_obj.booster_embed_text or ""),
            str(config_obj.booster_embed_image_url or ""),
            str(config_obj.influencer_embed_text or ""),
            str(config_obj.influencer_embed_image_url or ""),
            str(config_obj.notifications_embed_text or ""),
            str(config_obj.notifications_embed_image_url or ""),
            int(config_obj.castigo_role_id),
            int(config_obj.muted_role_id),
            int(config_obj.log_category_id),
            int(config_obj.welcome_delete_seconds),
            int(config_obj.command_delete_seconds),
            int(config_obj.default_timeout_minutes),
            json.dumps(config_obj.admin_user_ids),
            json.dumps(config_obj.admin_role_ids),
            json.dumps(config_obj.enabled_modules),
            str(config_obj.welcome_message_text or ""),
            str(config_obj.welcome_message_prefix or ""),
            int(config_obj.invites_fetch_cooldown_seconds),
            int(config_obj.audit_log_cache_seconds),
            int(config_obj.channel_audit_cache_seconds),
            int(config_obj.voice_audit_delay_seconds),
            int(config_obj.voice_audit_max_age_seconds),
            1 if config_obj.voice_audit_strict else 0,
            1 if config_obj.voice_audit_allow_multi_disconnect else 0,
            int(config_obj.voice_call_min_seconds),
            int(config_obj.clear_purge_limit),
            int(config_obj.clear_purge_batch_size),
            int(config_obj.clear_purge_batch_delay_seconds),
            int(config_obj.call_time_delete_seconds),
            int(config_obj.top_call_delete_seconds),
            int(config_obj.insta_boys_channel_id),
            int(config_obj.insta_girls_channel_id),
            json.dumps(config_obj.insta_reaction_emoji_ids),
            float(config_obj.insta_reaction_delay_seconds),
            int(config_obj.insta_reaction_min_interval_seconds),
            int(config_obj.insta_reaction_cache_max),
            int(config_obj.member_topic_channel_id),
            str(config_obj.member_topic_template or ""),
            int(config_obj.member_topic_cooldown_seconds),
            1 if config_obj.member_topic_use_emoji else 0,
            json.dumps(config_obj.member_topic_digit_emoji_ids),
            int(config_obj.support_form_channel_id),
            int(config_obj.support_ticket_channel_id),
            int(config_obj.support_ticket_log_channel_id),
            int(config_obj.insta_verification_form_channel_id),
            int(config_obj.insta_verification_ticket_channel_id),
            int(config_obj.insta_verification_log_channel_id),
            str(config_obj.support_embed_text or ""),
            str(config_obj.support_embed_image_url or ""),
            str(config_obj.insta_verification_embed_text or ""),
            str(config_obj.insta_verification_embed_image_url or ""),
            json.dumps(config_obj.support_staff_role_ids),
            json.dumps(config_obj.insta_verification_staff_role_ids),
            json.dumps(config_obj.support_types),
            1 if config_obj.anti_spam_enabled else 0,
            int(config_obj.anti_spam_message_limit),
            int(config_obj.anti_spam_window_seconds),
            int(config_obj.anti_spam_timeout_minutes),
            1 if config_obj.anti_spam_delete_messages else 0,
            1 if config_obj.anti_spam_log else 0,
            1 if config_obj.anti_crash_enabled else 0,
            1 if config_obj.anti_crash_log else 0,
            1 if config_obj.anti_role_delete_enabled else 0,
            int(config_obj.anti_role_delete_limit),
            int(config_obj.anti_role_delete_window_minutes),
            int(config_obj.anti_role_delete_log_channel_id),
            str(config_obj.anti_role_delete_action or "remove_roles"),
            1 if config_obj.anti_kick_enabled else 0,
            int(config_obj.anti_kick_limit),
            int(config_obj.anti_kick_window_minutes),
            int(config_obj.anti_kick_log_channel_id),
            str(config_obj.anti_kick_action or "remove_roles"),
            1 if config_obj.anti_ban_enabled else 0,
            int(config_obj.anti_ban_limit),
            int(config_obj.anti_ban_window_minutes),
            int(config_obj.anti_ban_log_channel_id),
            str(config_obj.anti_ban_action or "remove_roles"),
            1 if config_obj.anti_channel_delete_enabled else 0,
            int(config_obj.anti_channel_delete_limit),
            int(config_obj.anti_channel_delete_window_minutes),
            int(config_obj.anti_channel_delete_log_channel_id),
            str(config_obj.anti_channel_delete_action or "remove_roles"),
            1 if config_obj.min_account_age_enabled else 0,
            int(config_obj.min_account_age_days),
            1 if config_obj.xp_enabled else 0,
            int(config_obj.xp_message_points),
            int(config_obj.xp_message_batch_size),
            int(config_obj.xp_message_batch_points),
            int(config_obj.xp_message_cooldown_seconds),
            int(config_obj.xp_voice_points_per_hour),
            1 if config_obj.voice_chat_cleanup_enabled else 0,
            str(config_obj.voice_chat_cleanup_time or "03:00"),
            json.dumps(config_obj.slash_enabled_commands),
            json.dumps(config_obj.command_role_ids),
        ),
    )


def _fetch_config(guild_id: int) -> GuildConfig | None:
    """Fetch guild config from database by guild ID.
    
    Retrieves all fields and performs type coercion and deserialization.
    
    Args:
        guild_id: Discord guild ID.
        
    Returns:
        GuildConfig instance if found, None if no row exists.
    """
    row = database.fetchone(
        """
        SELECT
            guild_id,
            prefix,
            language,
            log_channel_id,
            command_channel_id,
            welcome_channel_id,
            rules_channel_id,
            booster_channel_id,
            influencer_channel_id,
            notifications_channel_id,
            notifications_role_id,
            vip_role_ids,
            vip_settings,
            shawty_role_id,
            vip_call_limit,
            rules_embed_text,
            rules_embed_image_url,
            booster_embed_text,
            booster_embed_image_url,
            influencer_embed_text,
            influencer_embed_image_url,
            notifications_embed_text,
            notifications_embed_image_url,
            castigo_role_id,
            muted_role_id,
            log_category_id,
            welcome_delete_seconds,
            command_delete_seconds,
            default_timeout_minutes,
            admin_user_ids,
            admin_role_ids,
            enabled_modules,
            welcome_message_text,
            welcome_message_prefix,
            invites_fetch_cooldown_seconds,
            audit_log_cache_seconds,
            channel_audit_cache_seconds,
            voice_audit_delay_seconds,
            voice_audit_max_age_seconds,
            voice_audit_strict,
            voice_audit_allow_multi_disconnect,
            voice_call_min_seconds,
            clear_purge_limit,
            clear_purge_batch_size,
            clear_purge_batch_delay_seconds,
            call_time_delete_seconds,
            top_call_delete_seconds,
            insta_boys_channel_id,
            insta_girls_channel_id,
            insta_reaction_emoji_ids,
            insta_reaction_delay_seconds,
            insta_reaction_min_interval_seconds,
            insta_reaction_cache_max,
            member_topic_channel_id,
            member_topic_template,
            member_topic_cooldown_seconds,
            member_topic_use_emoji,
            member_topic_digit_emoji_ids,
            support_form_channel_id,
            support_ticket_channel_id,
            support_ticket_log_channel_id,
            insta_verification_form_channel_id,
            insta_verification_ticket_channel_id,
            insta_verification_log_channel_id,
            support_embed_text,
            support_embed_image_url,
            insta_verification_embed_text,
            insta_verification_embed_image_url,
            support_staff_role_ids,
            insta_verification_staff_role_ids,
            support_types,
            anti_spam_enabled,
            anti_spam_message_limit,
            anti_spam_window_seconds,
            anti_spam_timeout_minutes,
            anti_spam_delete_messages,
            anti_spam_log,
            anti_crash_enabled,
            anti_crash_log,
            anti_role_delete_enabled,
            anti_role_delete_limit,
            anti_role_delete_window_minutes,
            anti_role_delete_log_channel_id,
            anti_role_delete_action,
            anti_kick_enabled,
            anti_kick_limit,
            anti_kick_window_minutes,
            anti_kick_log_channel_id,
            anti_kick_action,
            anti_ban_enabled,
            anti_ban_limit,
            anti_ban_window_minutes,
            anti_ban_log_channel_id,
            anti_ban_action,
            anti_channel_delete_enabled,
            anti_channel_delete_limit,
            anti_channel_delete_window_minutes,
            anti_channel_delete_log_channel_id,
            anti_channel_delete_action,
            min_account_age_enabled,
            min_account_age_days,
            xp_enabled,
            xp_message_points,
            xp_message_batch_size,
            xp_message_batch_points,
            xp_message_cooldown_seconds,
            xp_voice_points_per_hour,
            voice_chat_cleanup_enabled,
            voice_chat_cleanup_time,
            slash_enabled_commands,
            command_role_ids
        FROM guild_configs
        WHERE guild_id = ?
        """,
        (_normalize_guild_id(guild_id),),
    )
    if not row:
        return None
    return _row_to_config(row)


def _ensure_guild_config_sync(guild_id: int) -> GuildConfig:
    """Synchronously ensure a guild config exists with complete data.
    
    Implements the cache-first pattern:
    1. Check TTL cache for valid entry
    2. If not cached, fetch from DB
    3. If not in DB, create with defaults
    4. Update cache and return
    
    Args:
        guild_id: Discord guild ID.
        
    Returns:
        GuildConfig instance (from cache, DB, or newly created defaults).
    """
    normalized_id = _normalize_guild_id(guild_id)
    cached = _get_cached(normalized_id)
    if cached:
        return cached
    config_obj = _fetch_config(normalized_id)
    if config_obj is None:
        config_obj = _build_default_config(normalized_id)
        _insert_config(config_obj)
    _set_cache(config_obj)
    return config_obj


async def get_guild_config(guild_id: int) -> GuildConfig:
    """Asynchronously fetch guild config (async wrapper).
    
    Runs sync operation in thread pool to avoid blocking event loop.
    Implements cache-first retrieval with TTL validation.
    
    Args:
        guild_id: Discord guild ID.
        
    Returns:
        GuildConfig instance from cache or database.
    """
    return await asyncio.to_thread(_ensure_guild_config_sync, _normalize_guild_id(guild_id))


def _update_config_sync(guild_id: int, updates: dict) -> GuildConfig:
    """Synchronously update guild config with new values.
    
    Implements full validation flow:
    1. Fetch current config
    2. Apply updates to dataclass
    3. Normalize and validate all fields
    4. Persist to database
    5. Update cache
    
    All numeric ranges, boolean values, JSON fields, and string defaults
    are validated/coerced during this process.
    
    Args:
        guild_id: Discord guild ID.
        updates: Dict of field names and values to update.
        
    Returns:
        Updated and validated GuildConfig instance.
    """
    normalized_id = _normalize_guild_id(guild_id)
    current = _ensure_guild_config_sync(normalized_id)
    data = current.__dict__.copy()
    data.update(updates or {})
    config_obj = GuildConfig(**data)

    config_obj.prefix = str(config_obj.prefix or "").strip() or config.DEFAULT_PREFIX
    config_obj.language = str(config_obj.language or "").strip() or config.DEFAULT_LANGUAGE
    config_obj.log_channel_id = max(0, _coerce_int(config_obj.log_channel_id, 0))
    config_obj.command_channel_id = max(0, _coerce_int(config_obj.command_channel_id, 0))
    config_obj.welcome_channel_id = max(0, _coerce_int(config_obj.welcome_channel_id, 0))
    config_obj.rules_channel_id = max(0, _coerce_int(config_obj.rules_channel_id, 0))
    config_obj.booster_channel_id = max(0, _coerce_int(config_obj.booster_channel_id, 0))
    config_obj.influencer_channel_id = max(0, _coerce_int(config_obj.influencer_channel_id, 0))
    config_obj.notifications_channel_id = max(
        0,
        _coerce_int(config_obj.notifications_channel_id, 0),
    )
    config_obj.notifications_role_id = max(
        0,
        _coerce_int(config_obj.notifications_role_id, 0),
    )
    config_obj.vip_role_ids = _normalize_ids(config_obj.vip_role_ids)
    if not isinstance(config_obj.vip_settings, dict):
        config_obj.vip_settings = _deserialize_json_dict(config_obj.vip_settings, {})
    config_obj.shawty_role_id = max(0, _coerce_int(config_obj.shawty_role_id, 0))
    config_obj.vip_call_limit = _clamp_int(config_obj.vip_call_limit, 1, 5)
    config_obj.rules_embed_text = str(config_obj.rules_embed_text or "").strip()
    config_obj.rules_embed_image_url = str(config_obj.rules_embed_image_url or "").strip()
    config_obj.booster_embed_text = str(config_obj.booster_embed_text or "").strip()
    config_obj.booster_embed_image_url = str(config_obj.booster_embed_image_url or "").strip()
    config_obj.influencer_embed_text = str(config_obj.influencer_embed_text or "").strip()
    config_obj.influencer_embed_image_url = str(config_obj.influencer_embed_image_url or "").strip()
    config_obj.notifications_embed_text = str(config_obj.notifications_embed_text or "").strip()
    config_obj.notifications_embed_image_url = str(
        config_obj.notifications_embed_image_url or ""
    ).strip()
    config_obj.castigo_role_id = max(0, _coerce_int(config_obj.castigo_role_id, 0))
    config_obj.muted_role_id = max(0, _coerce_int(config_obj.muted_role_id, 0))
    config_obj.log_category_id = max(0, _coerce_int(config_obj.log_category_id, 0))
    config_obj.welcome_delete_seconds = _clamp_int(config_obj.welcome_delete_seconds, 0, 86400)
    config_obj.command_delete_seconds = _clamp_int(config_obj.command_delete_seconds, 0, 86400)
    config_obj.default_timeout_minutes = _clamp_int(config_obj.default_timeout_minutes, 0, 10080)
    config_obj.admin_user_ids = _normalize_ids(config_obj.admin_user_ids)
    config_obj.admin_role_ids = _normalize_ids(config_obj.admin_role_ids)
    config_obj.enabled_modules = _normalize_modules(config_obj.enabled_modules, default_to_all=False)
    config_obj.welcome_message_text = (
        str(config_obj.welcome_message_text or "").strip()
        or str(config.DEFAULT_WELCOME_MESSAGE_TEXT or "").strip()
        or "Bem Vindo(a) a TDW"
    )
    config_obj.welcome_message_prefix = str(config_obj.welcome_message_prefix or "").strip()
    config_obj.invites_fetch_cooldown_seconds = _clamp_int(
        config_obj.invites_fetch_cooldown_seconds, 0, 3600
    )
    config_obj.audit_log_cache_seconds = _clamp_int(config_obj.audit_log_cache_seconds, 0, 3600)
    config_obj.channel_audit_cache_seconds = _clamp_int(
        config_obj.channel_audit_cache_seconds, 0, 3600
    )
    config_obj.voice_audit_delay_seconds = _clamp_int(config_obj.voice_audit_delay_seconds, 0, 60)
    config_obj.voice_audit_max_age_seconds = _clamp_int(
        config_obj.voice_audit_max_age_seconds, 0, 120
    )
    config_obj.voice_audit_strict = _coerce_bool(config_obj.voice_audit_strict, False)
    config_obj.voice_audit_allow_multi_disconnect = _coerce_bool(
        config_obj.voice_audit_allow_multi_disconnect, True
    )
    config_obj.voice_call_min_seconds = _clamp_int(config_obj.voice_call_min_seconds, 0, 86400)
    config_obj.clear_purge_limit = _clamp_int(config_obj.clear_purge_limit, 0, 10000)
    config_obj.clear_purge_batch_size = _clamp_int(config_obj.clear_purge_batch_size, 1, 100)
    config_obj.clear_purge_batch_delay_seconds = _clamp_int(
        config_obj.clear_purge_batch_delay_seconds, 0, 30
    )
    config_obj.call_time_delete_seconds = _clamp_int(config_obj.call_time_delete_seconds, 0, 86400)
    config_obj.top_call_delete_seconds = _clamp_int(config_obj.top_call_delete_seconds, 0, 86400)
    config_obj.insta_boys_channel_id = max(0, _coerce_int(config_obj.insta_boys_channel_id, 0))
    config_obj.insta_girls_channel_id = max(0, _coerce_int(config_obj.insta_girls_channel_id, 0))
    config_obj.insta_reaction_emoji_ids = _normalize_ids(config_obj.insta_reaction_emoji_ids)
    config_obj.insta_reaction_delay_seconds = max(
        0.0, min(10.0, _coerce_float(config_obj.insta_reaction_delay_seconds, 0.0))
    )
    config_obj.insta_reaction_min_interval_seconds = _clamp_int(
        config_obj.insta_reaction_min_interval_seconds, 0, 3600
    )
    config_obj.insta_reaction_cache_max = _clamp_int(config_obj.insta_reaction_cache_max, 100, 10000)
    config_obj.member_topic_channel_id = max(0, _coerce_int(config_obj.member_topic_channel_id, 0))
    config_obj.member_topic_template = (
        str(config_obj.member_topic_template or "").strip()
        or str(config.DEFAULT_MEMBER_TOPIC_TEMPLATE or "").strip()
        or "MEMBROS TDW: {count}"
    )
    config_obj.member_topic_cooldown_seconds = _clamp_int(
        config_obj.member_topic_cooldown_seconds, 0, 3600
    )
    config_obj.member_topic_use_emoji = _coerce_bool(config_obj.member_topic_use_emoji, True)
    config_obj.member_topic_digit_emoji_ids = _normalize_digit_emoji_ids(
        config_obj.member_topic_digit_emoji_ids
    )
    config_obj.support_form_channel_id = max(
        0, _coerce_int(config_obj.support_form_channel_id, 0)
    )
    config_obj.support_ticket_channel_id = max(
        0, _coerce_int(config_obj.support_ticket_channel_id, 0)
    )
    config_obj.support_ticket_log_channel_id = max(
        0, _coerce_int(config_obj.support_ticket_log_channel_id, 0)
    )
    config_obj.insta_verification_form_channel_id = max(
        0, _coerce_int(config_obj.insta_verification_form_channel_id, 0)
    )
    config_obj.insta_verification_ticket_channel_id = max(
        0, _coerce_int(config_obj.insta_verification_ticket_channel_id, 0)
    )
    config_obj.insta_verification_log_channel_id = max(
        0, _coerce_int(config_obj.insta_verification_log_channel_id, 0)
    )
    config_obj.support_embed_text = str(config_obj.support_embed_text or "").strip()
    config_obj.support_embed_image_url = str(
        config_obj.support_embed_image_url or ""
    ).strip()
    config_obj.insta_verification_embed_text = str(
        config_obj.insta_verification_embed_text or ""
    ).strip()
    config_obj.insta_verification_embed_image_url = str(
        config_obj.insta_verification_embed_image_url or ""
    ).strip()
    config_obj.support_staff_role_ids = _normalize_ids(
        config_obj.support_staff_role_ids
    )
    config_obj.insta_verification_staff_role_ids = _normalize_ids(
        config_obj.insta_verification_staff_role_ids
    )
    config_obj.support_types = _normalize_label_list(config_obj.support_types)
    config_obj.anti_spam_enabled = _coerce_bool(config_obj.anti_spam_enabled, True)
    config_obj.anti_spam_message_limit = _clamp_int(config_obj.anti_spam_message_limit, 2, 50)
    config_obj.anti_spam_window_seconds = _clamp_int(config_obj.anti_spam_window_seconds, 2, 120)
    config_obj.anti_spam_timeout_minutes = _clamp_int(config_obj.anti_spam_timeout_minutes, 0, 1440)
    config_obj.anti_spam_delete_messages = _coerce_bool(config_obj.anti_spam_delete_messages, True)
    config_obj.anti_spam_log = _coerce_bool(config_obj.anti_spam_log, True)
    config_obj.anti_crash_enabled = _coerce_bool(config_obj.anti_crash_enabled, True)
    config_obj.anti_crash_log = _coerce_bool(config_obj.anti_crash_log, True)
    config_obj.anti_role_delete_enabled = _coerce_bool(
        config_obj.anti_role_delete_enabled, False
    )
    config_obj.anti_role_delete_limit = _clamp_int(config_obj.anti_role_delete_limit, 1, 50)
    config_obj.anti_role_delete_window_minutes = _clamp_int(
        config_obj.anti_role_delete_window_minutes, 1, 120
    )
    config_obj.anti_role_delete_log_channel_id = max(
        0, _coerce_int(config_obj.anti_role_delete_log_channel_id, 0)
    )
    config_obj.anti_role_delete_action = _normalize_role_delete_action(
        config_obj.anti_role_delete_action, "remove_roles"
    )
    config_obj.anti_kick_enabled = _coerce_bool(config_obj.anti_kick_enabled, False)
    config_obj.anti_kick_limit = _clamp_int(config_obj.anti_kick_limit, 1, 50)
    config_obj.anti_kick_window_minutes = _clamp_int(
        config_obj.anti_kick_window_minutes, 1, 120
    )
    config_obj.anti_kick_log_channel_id = max(
        0, _coerce_int(config_obj.anti_kick_log_channel_id, 0)
    )
    config_obj.anti_kick_action = _normalize_role_delete_action(
        config_obj.anti_kick_action, "remove_roles"
    )
    config_obj.anti_ban_enabled = _coerce_bool(config_obj.anti_ban_enabled, False)
    config_obj.anti_ban_limit = _clamp_int(config_obj.anti_ban_limit, 1, 50)
    config_obj.anti_ban_window_minutes = _clamp_int(
        config_obj.anti_ban_window_minutes, 1, 120
    )
    config_obj.anti_ban_log_channel_id = max(
        0, _coerce_int(config_obj.anti_ban_log_channel_id, 0)
    )
    config_obj.anti_ban_action = _normalize_role_delete_action(
        config_obj.anti_ban_action, "remove_roles"
    )
    config_obj.anti_channel_delete_enabled = _coerce_bool(
        config_obj.anti_channel_delete_enabled, False
    )
    config_obj.anti_channel_delete_limit = _clamp_int(
        config_obj.anti_channel_delete_limit, 1, 50
    )
    config_obj.anti_channel_delete_window_minutes = _clamp_int(
        config_obj.anti_channel_delete_window_minutes, 1, 120
    )
    config_obj.anti_channel_delete_log_channel_id = max(
        0, _coerce_int(config_obj.anti_channel_delete_log_channel_id, 0)
    )
    config_obj.anti_channel_delete_action = _normalize_role_delete_action(
        config_obj.anti_channel_delete_action, "remove_roles"
    )
    config_obj.min_account_age_enabled = _coerce_bool(config_obj.min_account_age_enabled, False)
    config_obj.min_account_age_days = _clamp_int(config_obj.min_account_age_days, 0, 3650)
    config_obj.xp_enabled = _coerce_bool(config_obj.xp_enabled, False)
    config_obj.xp_message_points = _clamp_int(config_obj.xp_message_points, 0, 1000)
    config_obj.xp_message_batch_size = _clamp_int(config_obj.xp_message_batch_size, 1, 1000)
    config_obj.xp_message_batch_points = _clamp_int(
        config_obj.xp_message_batch_points, 0, 1000
    )
    config_obj.xp_message_cooldown_seconds = _clamp_int(
        config_obj.xp_message_cooldown_seconds, 0, 3600
    )
    config_obj.xp_voice_points_per_hour = _clamp_int(
        config_obj.xp_voice_points_per_hour, 0, 10000
    )
    config_obj.voice_chat_cleanup_enabled = _coerce_bool(
        config_obj.voice_chat_cleanup_enabled, False
    )
    config_obj.voice_chat_cleanup_time = _normalize_hhmm(
        config_obj.voice_chat_cleanup_time, "03:00"
    )
    config_obj.slash_enabled_commands = _normalize_command_names(
        config_obj.slash_enabled_commands
    )
    config_obj.command_role_ids = _normalize_command_role_ids(config_obj.command_role_ids)

    database.execute(
        """
        UPDATE guild_configs SET
            prefix = ?,
            language = ?,
            log_channel_id = ?,
            command_channel_id = ?,
            welcome_channel_id = ?,
            rules_channel_id = ?,
            booster_channel_id = ?,
            influencer_channel_id = ?,
            notifications_channel_id = ?,
            notifications_role_id = ?,
            vip_role_ids = ?,
            vip_settings = ?,
            shawty_role_id = ?,
            vip_call_limit = ?,
            rules_embed_text = ?,
            rules_embed_image_url = ?,
            booster_embed_text = ?,
            booster_embed_image_url = ?,
            influencer_embed_text = ?,
            influencer_embed_image_url = ?,
            notifications_embed_text = ?,
            notifications_embed_image_url = ?,
            castigo_role_id = ?,
            muted_role_id = ?,
            log_category_id = ?,
            welcome_delete_seconds = ?,
            command_delete_seconds = ?,
            default_timeout_minutes = ?,
            admin_user_ids = ?,
            admin_role_ids = ?,
            enabled_modules = ?,
            welcome_message_text = ?,
            welcome_message_prefix = ?,
            invites_fetch_cooldown_seconds = ?,
            audit_log_cache_seconds = ?,
            channel_audit_cache_seconds = ?,
            voice_audit_delay_seconds = ?,
            voice_audit_max_age_seconds = ?,
            voice_audit_strict = ?,
            voice_audit_allow_multi_disconnect = ?,
            voice_call_min_seconds = ?,
            clear_purge_limit = ?,
            clear_purge_batch_size = ?,
            clear_purge_batch_delay_seconds = ?,
            call_time_delete_seconds = ?,
            top_call_delete_seconds = ?,
            insta_boys_channel_id = ?,
            insta_girls_channel_id = ?,
            insta_reaction_emoji_ids = ?,
            insta_reaction_delay_seconds = ?,
            insta_reaction_min_interval_seconds = ?,
            insta_reaction_cache_max = ?,
            member_topic_channel_id = ?,
            member_topic_template = ?,
            member_topic_cooldown_seconds = ?,
            member_topic_use_emoji = ?,
            member_topic_digit_emoji_ids = ?,
            support_form_channel_id = ?,
            support_ticket_channel_id = ?,
            support_ticket_log_channel_id = ?,
            insta_verification_form_channel_id = ?,
            insta_verification_ticket_channel_id = ?,
            insta_verification_log_channel_id = ?,
            support_embed_text = ?,
            support_embed_image_url = ?,
            insta_verification_embed_text = ?,
            insta_verification_embed_image_url = ?,
            support_staff_role_ids = ?,
            insta_verification_staff_role_ids = ?,
            support_types = ?,
            anti_spam_enabled = ?,
            anti_spam_message_limit = ?,
            anti_spam_window_seconds = ?,
            anti_spam_timeout_minutes = ?,
            anti_spam_delete_messages = ?,
            anti_spam_log = ?,
            anti_crash_enabled = ?,
            anti_crash_log = ?,
            anti_role_delete_enabled = ?,
            anti_role_delete_limit = ?,
            anti_role_delete_window_minutes = ?,
            anti_role_delete_log_channel_id = ?,
            anti_role_delete_action = ?,
            anti_kick_enabled = ?,
            anti_kick_limit = ?,
            anti_kick_window_minutes = ?,
            anti_kick_log_channel_id = ?,
            anti_kick_action = ?,
            anti_ban_enabled = ?,
            anti_ban_limit = ?,
            anti_ban_window_minutes = ?,
            anti_ban_log_channel_id = ?,
            anti_ban_action = ?,
            anti_channel_delete_enabled = ?,
            anti_channel_delete_limit = ?,
            anti_channel_delete_window_minutes = ?,
            anti_channel_delete_log_channel_id = ?,
            anti_channel_delete_action = ?,
            min_account_age_enabled = ?,
            min_account_age_days = ?,
            xp_enabled = ?,
            xp_message_points = ?,
            xp_message_batch_size = ?,
            xp_message_batch_points = ?,
            xp_message_cooldown_seconds = ?,
            xp_voice_points_per_hour = ?,
            voice_chat_cleanup_enabled = ?,
            voice_chat_cleanup_time = ?,
            slash_enabled_commands = ?,
            command_role_ids = ?
        WHERE guild_id = ?
        """,
        (
            config_obj.prefix,
            config_obj.language,
            int(config_obj.log_channel_id),
            int(config_obj.command_channel_id),
            int(config_obj.welcome_channel_id),
            int(config_obj.rules_channel_id),
            int(config_obj.booster_channel_id),
            int(config_obj.influencer_channel_id),
            int(config_obj.notifications_channel_id),
            int(config_obj.notifications_role_id),
            json.dumps(config_obj.vip_role_ids),
            json.dumps(config_obj.vip_settings),
            int(config_obj.shawty_role_id),
            int(config_obj.vip_call_limit),
            str(config_obj.rules_embed_text or ""),
            str(config_obj.rules_embed_image_url or ""),
            str(config_obj.booster_embed_text or ""),
            str(config_obj.booster_embed_image_url or ""),
            str(config_obj.influencer_embed_text or ""),
            str(config_obj.influencer_embed_image_url or ""),
            str(config_obj.notifications_embed_text or ""),
            str(config_obj.notifications_embed_image_url or ""),
            int(config_obj.castigo_role_id),
            int(config_obj.muted_role_id),
            int(config_obj.log_category_id),
            int(config_obj.welcome_delete_seconds),
            int(config_obj.command_delete_seconds),
            int(config_obj.default_timeout_minutes),
            json.dumps(config_obj.admin_user_ids),
            json.dumps(config_obj.admin_role_ids),
            json.dumps(config_obj.enabled_modules),
            str(config_obj.welcome_message_text or ""),
            str(config_obj.welcome_message_prefix or ""),
            int(config_obj.invites_fetch_cooldown_seconds),
            int(config_obj.audit_log_cache_seconds),
            int(config_obj.channel_audit_cache_seconds),
            int(config_obj.voice_audit_delay_seconds),
            int(config_obj.voice_audit_max_age_seconds),
            1 if config_obj.voice_audit_strict else 0,
            1 if config_obj.voice_audit_allow_multi_disconnect else 0,
            int(config_obj.voice_call_min_seconds),
            int(config_obj.clear_purge_limit),
            int(config_obj.clear_purge_batch_size),
            int(config_obj.clear_purge_batch_delay_seconds),
            int(config_obj.call_time_delete_seconds),
            int(config_obj.top_call_delete_seconds),
            int(config_obj.insta_boys_channel_id),
            int(config_obj.insta_girls_channel_id),
            json.dumps(config_obj.insta_reaction_emoji_ids),
            float(config_obj.insta_reaction_delay_seconds),
            int(config_obj.insta_reaction_min_interval_seconds),
            int(config_obj.insta_reaction_cache_max),
            int(config_obj.member_topic_channel_id),
            str(config_obj.member_topic_template or ""),
            int(config_obj.member_topic_cooldown_seconds),
            1 if config_obj.member_topic_use_emoji else 0,
            json.dumps(config_obj.member_topic_digit_emoji_ids),
            int(config_obj.support_form_channel_id),
            int(config_obj.support_ticket_channel_id),
            int(config_obj.support_ticket_log_channel_id),
            int(config_obj.insta_verification_form_channel_id),
            int(config_obj.insta_verification_ticket_channel_id),
            int(config_obj.insta_verification_log_channel_id),
            str(config_obj.support_embed_text or ""),
            str(config_obj.support_embed_image_url or ""),
            str(config_obj.insta_verification_embed_text or ""),
            str(config_obj.insta_verification_embed_image_url or ""),
            json.dumps(config_obj.support_staff_role_ids),
            json.dumps(config_obj.insta_verification_staff_role_ids),
            json.dumps(config_obj.support_types),
            1 if config_obj.anti_spam_enabled else 0,
            int(config_obj.anti_spam_message_limit),
            int(config_obj.anti_spam_window_seconds),
            int(config_obj.anti_spam_timeout_minutes),
            1 if config_obj.anti_spam_delete_messages else 0,
            1 if config_obj.anti_spam_log else 0,
            1 if config_obj.anti_crash_enabled else 0,
            1 if config_obj.anti_crash_log else 0,
            1 if config_obj.anti_role_delete_enabled else 0,
            int(config_obj.anti_role_delete_limit),
            int(config_obj.anti_role_delete_window_minutes),
            int(config_obj.anti_role_delete_log_channel_id),
            str(config_obj.anti_role_delete_action or "remove_roles"),
            1 if config_obj.anti_kick_enabled else 0,
            int(config_obj.anti_kick_limit),
            int(config_obj.anti_kick_window_minutes),
            int(config_obj.anti_kick_log_channel_id),
            str(config_obj.anti_kick_action or "remove_roles"),
            1 if config_obj.anti_ban_enabled else 0,
            int(config_obj.anti_ban_limit),
            int(config_obj.anti_ban_window_minutes),
            int(config_obj.anti_ban_log_channel_id),
            str(config_obj.anti_ban_action or "remove_roles"),
            1 if config_obj.anti_channel_delete_enabled else 0,
            int(config_obj.anti_channel_delete_limit),
            int(config_obj.anti_channel_delete_window_minutes),
            int(config_obj.anti_channel_delete_log_channel_id),
            str(config_obj.anti_channel_delete_action or "remove_roles"),
            1 if config_obj.min_account_age_enabled else 0,
            int(config_obj.min_account_age_days),
            1 if config_obj.xp_enabled else 0,
            int(config_obj.xp_message_points),
            int(config_obj.xp_message_batch_size),
            int(config_obj.xp_message_batch_points),
            int(config_obj.xp_message_cooldown_seconds),
            int(config_obj.xp_voice_points_per_hour),
            1 if config_obj.voice_chat_cleanup_enabled else 0,
            str(config_obj.voice_chat_cleanup_time or "03:00"),
            json.dumps(config_obj.slash_enabled_commands),
            json.dumps(config_obj.command_role_ids),
            int(config_obj.guild_id),
        ),
    )
    _set_cache(config_obj)
    return config_obj


async def update_guild_config(guild_id: int, updates: dict) -> GuildConfig:
    """Asynchronously update guild config (async wrapper).
    
    Runs sync validation and persistence in thread pool to avoid blocking
    event loop. Automatically invalidates cache after update.
    
    Args:
        guild_id: Discord guild ID.
        updates: Dict of field names and values to update. Only provided
                fields are updated; others retain current values.
        
    Returns:
        Updated and validated GuildConfig instance.
    """
    return await asyncio.to_thread(_update_config_sync, _normalize_guild_id(guild_id), updates)
