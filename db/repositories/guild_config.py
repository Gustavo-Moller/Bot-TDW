import asyncio
import json
import threading
import time
import logging
from typing import Any
import config
from db import database
from db.schema_helpers import get_existing_columns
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
)
from db.models import GuildConfig
from .common import _normalize_guild_id, _normalize_columns

# Cache configuration
CACHE_TTL_SECONDS: int = 60
_cache: dict[int, tuple[GuildConfig, float]] = {}
_cache_lock = threading.Lock()
logger = logging.getLogger("db.guild_config")
_guild_id_bigint_checked = False
_guild_id_bigint_lock = threading.Lock()


def _normalize_domains(values) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = values.replace(",", "\n").splitlines()
    result = []
    seen = set()
    for value in values:
        domain = str(value or "").strip().lower()
        if domain.startswith("http://"):
            domain = domain[7:]
        elif domain.startswith("https://"):
            domain = domain[8:]
        domain = domain.strip().strip("/")
        if "/" in domain:
            domain = domain.split("/", 1)[0].strip()
        if domain.startswith("www."):
            domain = domain[4:]
        if not domain or "." not in domain or domain in seen:
            continue
        seen.add(domain)
        result.append(domain)
    return result


def _normalize_embed_color(value: Any, fallback: str = "#5865f2") -> str:
    raw = str(value or "").strip()
    if raw.startswith("#"):
        raw = raw[1:]
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        raw = fallback.lstrip("#")
    try:
        int(raw, 16)
    except ValueError:
        raw = fallback.lstrip("#")
    return f"#{raw.lower()}"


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
        (
            "vip_expiry_log_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_VIP_EXPIRY_LOG_CHANNEL_ID,
        ),
        (
            "vip_renewal_log_channel_id",
            "INTEGER NOT NULL",
            config.DEFAULT_VIP_RENEWAL_LOG_CHANNEL_ID,
        ),
        (
            "vip_expiry_notice_days",
            "TEXT NOT NULL",
            config.DEFAULT_VIP_EXPIRY_NOTICE_DAYS,
        ),
        (
            "vip_expiry_notice_window_seconds",
            "INTEGER NOT NULL",
            config.DEFAULT_VIP_EXPIRY_NOTICE_WINDOW_SECONDS,
        ),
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
        ("support_mention_staff", "INTEGER NOT NULL", config.DEFAULT_SUPPORT_MENTION_STAFF),
        (
            "support_require_close_reason",
            "INTEGER NOT NULL",
            config.DEFAULT_SUPPORT_REQUIRE_CLOSE_REASON,
        ),
        ("support_lock_to_claimer", "INTEGER NOT NULL", config.DEFAULT_SUPPORT_LOCK_TO_CLAIMER),
        (
            "support_business_hours_start",
            "TEXT NOT NULL",
            config.DEFAULT_SUPPORT_BUSINESS_HOURS_START,
        ),
        (
            "support_business_hours_end",
            "TEXT NOT NULL",
            config.DEFAULT_SUPPORT_BUSINESS_HOURS_END,
        ),
        (
            "support_enforce_business_hours",
            "INTEGER NOT NULL",
            config.DEFAULT_SUPPORT_ENFORCE_BUSINESS_HOURS,
        ),
        (
            "insta_verification_business_hours_start",
            "TEXT NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_START,
        ),
        (
            "insta_verification_business_hours_end",
            "TEXT NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_END,
        ),
        (
            "insta_verification_enforce_business_hours",
            "INTEGER NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_ENFORCE_BUSINESS_HOURS,
        ),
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
        ("support_embed_color", "TEXT NOT NULL", config.DEFAULT_SUPPORT_EMBED_COLOR),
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
        (
            "insta_verification_embed_color",
            "TEXT NOT NULL",
            config.DEFAULT_INSTA_VERIFICATION_EMBED_COLOR,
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
        ("anti_link_enabled", "INTEGER NOT NULL", config.DEFAULT_ANTI_LINK_ENABLED),
        (
            "anti_link_delete_messages",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_LINK_DELETE_MESSAGES,
        ),
        ("anti_link_log", "INTEGER NOT NULL", config.DEFAULT_ANTI_LINK_LOG),
        (
            "anti_link_timeout_minutes",
            "INTEGER NOT NULL",
            config.DEFAULT_ANTI_LINK_TIMEOUT_MINUTES,
        ),
        (
            "anti_link_allowed_domains",
            "TEXT NOT NULL",
            config.DEFAULT_ANTI_LINK_ALLOWED_DOMAINS,
        ),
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
        ("default_embed_color", "TEXT NOT NULL", config.DEFAULT_EMBED_COLOR),
        ("anti_bot_enabled", "INTEGER NOT NULL", 0),
        ("warn_limit", "INTEGER NOT NULL", config.DEFAULT_WARN_LIMIT),
        ("warn_action", "TEXT NOT NULL", config.DEFAULT_WARN_ACTION),
        ("suggestion_channel_id", "INTEGER NOT NULL", 0),
        ("migration_channel_id", "INTEGER NOT NULL", 0),
        ("migration_log_channel_id", "INTEGER NOT NULL", 0),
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
    existing = get_existing_columns("guild_configs")
    for name, definition in normalized:
        if name in existing:
            continue
        database.execute(f"ALTER TABLE guild_configs ADD COLUMN {definition}")
    _ensure_guild_id_bigint_postgres()


def _ensure_guild_id_bigint_postgres() -> None:
    global _guild_id_bigint_checked
    if _guild_id_bigint_checked:
        return
    if database.current_backend() != "postgres":
        _guild_id_bigint_checked = True
        return

    with _guild_id_bigint_lock:
        if _guild_id_bigint_checked:
            return
        row = database.fetchone(
            """
            SELECT data_type
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = 'guild_configs'
              AND column_name = 'guild_id'
            """
        )
        data_type = str(row[0]).strip().lower() if row and row[0] else ""
        if data_type == "integer":
            database.execute(
                'ALTER TABLE guild_configs ALTER COLUMN guild_id TYPE BIGINT'
            )
            logger.warning(
                "Auto-heal Postgres aplicado: guild_configs.guild_id convertido para BIGINT."
            )
        _guild_id_bigint_checked = True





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
        default_embed_color=_normalize_embed_color(config.DEFAULT_EMBED_COLOR),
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
        vip_expiry_log_channel_id=_coerce_int(
            config.DEFAULT_VIP_EXPIRY_LOG_CHANNEL_ID,
            0,
        ),
        vip_renewal_log_channel_id=_coerce_int(
            config.DEFAULT_VIP_RENEWAL_LOG_CHANNEL_ID,
            0,
        ),
        vip_expiry_notice_days=_normalize_ids(config.DEFAULT_VIP_EXPIRY_NOTICE_DAYS),
        vip_expiry_notice_window_seconds=_coerce_int(
            config.DEFAULT_VIP_EXPIRY_NOTICE_WINDOW_SECONDS,
            3600,
        ),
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
        support_mention_staff=_coerce_bool(config.DEFAULT_SUPPORT_MENTION_STAFF, True),
        support_require_close_reason=_coerce_bool(
            config.DEFAULT_SUPPORT_REQUIRE_CLOSE_REASON, False
        ),
        support_lock_to_claimer=_coerce_bool(config.DEFAULT_SUPPORT_LOCK_TO_CLAIMER, False),
        support_business_hours_start=_normalize_hhmm(
            config.DEFAULT_SUPPORT_BUSINESS_HOURS_START, "13:00"
        ),
        support_business_hours_end=_normalize_hhmm(
            config.DEFAULT_SUPPORT_BUSINESS_HOURS_END, "23:00"
        ),
        support_enforce_business_hours=_coerce_bool(
            config.DEFAULT_SUPPORT_ENFORCE_BUSINESS_HOURS, False
        ),
        insta_verification_business_hours_start=_normalize_hhmm(
            config.DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_START, "13:00"
        ),
        insta_verification_business_hours_end=_normalize_hhmm(
            config.DEFAULT_INSTA_VERIFICATION_BUSINESS_HOURS_END, "23:00"
        ),
        insta_verification_enforce_business_hours=_coerce_bool(
            config.DEFAULT_INSTA_VERIFICATION_ENFORCE_BUSINESS_HOURS, False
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
        support_embed_color=_normalize_embed_color(config.DEFAULT_SUPPORT_EMBED_COLOR),
        insta_verification_embed_text=str(
            config.DEFAULT_INSTA_VERIFICATION_EMBED_TEXT or ""
        ).strip(),
        insta_verification_embed_image_url=str(
            config.DEFAULT_INSTA_VERIFICATION_EMBED_IMAGE_URL or ""
        ).strip(),
        insta_verification_embed_color=_normalize_embed_color(
            config.DEFAULT_INSTA_VERIFICATION_EMBED_COLOR
        ),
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
        anti_link_enabled=_coerce_bool(config.DEFAULT_ANTI_LINK_ENABLED, False),
        anti_link_delete_messages=_coerce_bool(
            config.DEFAULT_ANTI_LINK_DELETE_MESSAGES, True
        ),
        anti_link_log=_coerce_bool(config.DEFAULT_ANTI_LINK_LOG, True),
        anti_link_timeout_minutes=config.DEFAULT_ANTI_LINK_TIMEOUT_MINUTES,
        anti_link_allowed_domains=_normalize_domains(
            config.DEFAULT_ANTI_LINK_ALLOWED_DOMAINS
        ),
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
        suggestion_channel_id=0,
        slash_enabled_commands=_normalize_command_names(
            config.DEFAULT_SLASH_ENABLED_COMMANDS
        ),
        command_role_ids=_normalize_command_role_ids(config.DEFAULT_COMMAND_ROLE_IDS),
        anti_bot_enabled=_coerce_bool(config.DEFAULT_ANTI_BOT_ENABLED, False),
        warn_limit=int(config.DEFAULT_WARN_LIMIT),
        warn_action=str(config.DEFAULT_WARN_ACTION),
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
        vip_expiry_log_channel_id,
        vip_renewal_log_channel_id,
        vip_expiry_notice_days,
        vip_expiry_notice_window_seconds,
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
        support_mention_staff,
        support_require_close_reason,
        support_lock_to_claimer,
        support_business_hours_start,
        support_business_hours_end,
        support_enforce_business_hours,
        insta_verification_business_hours_start,
        insta_verification_business_hours_end,
        insta_verification_enforce_business_hours,
        insta_verification_form_channel_id,
        insta_verification_ticket_channel_id,
        insta_verification_log_channel_id,
        support_embed_text,
        support_embed_image_url,
        support_embed_color,
        insta_verification_embed_text,
        insta_verification_embed_image_url,
        insta_verification_embed_color,
        support_staff_role_ids,
        insta_verification_staff_role_ids,
        support_types,
        anti_spam_enabled,
        anti_spam_message_limit,
        anti_spam_window_seconds,
        anti_spam_timeout_minutes,
        anti_spam_delete_messages,
        anti_spam_log,
        anti_link_enabled,
        anti_link_delete_messages,
        anti_link_log,
        anti_link_timeout_minutes,
        anti_link_allowed_domains,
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
        suggestion_channel_id,
        voice_chat_cleanup_enabled,
        voice_chat_cleanup_time,
        slash_enabled_commands,
        command_role_ids,
        anti_bot_enabled,
        warn_limit,
        warn_action,
        *extra,
    ) = row
    default_embed_color = extra[0] if extra else config.DEFAULT_EMBED_COLOR
    config_obj = GuildConfig(
        guild_id=int(guild_id),
        prefix=str(prefix),
        language=str(language),
        default_embed_color=_normalize_embed_color(default_embed_color),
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
        vip_expiry_log_channel_id=_coerce_int(vip_expiry_log_channel_id, 0),
        vip_renewal_log_channel_id=_coerce_int(vip_renewal_log_channel_id, 0),
        vip_expiry_notice_days=_normalize_ids(
            _deserialize_json_list(vip_expiry_notice_days, [7, 3, 1])
        ),
        vip_expiry_notice_window_seconds=_coerce_int(
            vip_expiry_notice_window_seconds,
            3600,
        ),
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
        support_mention_staff=_coerce_bool(support_mention_staff, True),
        support_require_close_reason=_coerce_bool(support_require_close_reason, False),
        support_lock_to_claimer=_coerce_bool(support_lock_to_claimer, False),
        support_business_hours_start=_normalize_hhmm(support_business_hours_start, "13:00"),
        support_business_hours_end=_normalize_hhmm(support_business_hours_end, "23:00"),
        support_enforce_business_hours=_coerce_bool(
            support_enforce_business_hours, False
        ),
        insta_verification_business_hours_start=_normalize_hhmm(
            insta_verification_business_hours_start, "13:00"
        ),
        insta_verification_business_hours_end=_normalize_hhmm(
            insta_verification_business_hours_end, "23:00"
        ),
        insta_verification_enforce_business_hours=_coerce_bool(
            insta_verification_enforce_business_hours, False
        ),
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
        support_embed_color=_normalize_embed_color(support_embed_color),
        insta_verification_embed_text=str(insta_verification_embed_text or "").strip(),
        insta_verification_embed_image_url=str(
            insta_verification_embed_image_url or ""
        ).strip(),
        insta_verification_embed_color=_normalize_embed_color(
            insta_verification_embed_color
        ),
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
        anti_link_enabled=_coerce_bool(anti_link_enabled, False),
        anti_link_delete_messages=_coerce_bool(anti_link_delete_messages, True),
        anti_link_log=_coerce_bool(anti_link_log, True),
        anti_link_timeout_minutes=_coerce_int(anti_link_timeout_minutes, 0),
        anti_link_allowed_domains=_normalize_domains(
            _deserialize_json_list(
                anti_link_allowed_domains,
                config.DEFAULT_ANTI_LINK_ALLOWED_DOMAINS,
            )
        ),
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
        suggestion_channel_id=_coerce_int(suggestion_channel_id, 0),
        voice_chat_cleanup_enabled=_coerce_bool(voice_chat_cleanup_enabled, False),
        voice_chat_cleanup_time=_normalize_hhmm(voice_chat_cleanup_time, "03:00"),
        slash_enabled_commands=_normalize_command_names(
            _deserialize_json_list(slash_enabled_commands, [])
        ),
        command_role_ids=_normalize_command_role_ids(
            _deserialize_json_dict(command_role_ids, {})
        ),
        anti_bot_enabled=_coerce_bool(anti_bot_enabled, False),
        warn_limit=int(warn_limit or config.DEFAULT_WARN_LIMIT),
        warn_action=str(warn_action or config.DEFAULT_WARN_ACTION),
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
    _ensure_guild_id_bigint_postgres()
    database.execute(
        "INSERT OR IGNORE INTO guild_configs (guild_id) VALUES (?)",
        (int(config_obj.guild_id),),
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
            vip_expiry_log_channel_id,
            vip_renewal_log_channel_id,
            vip_expiry_notice_days,
            vip_expiry_notice_window_seconds,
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
            support_mention_staff,
            support_require_close_reason,
            support_lock_to_claimer,
            support_business_hours_start,
            support_business_hours_end,
            support_enforce_business_hours,
            insta_verification_business_hours_start,
            insta_verification_business_hours_end,
            insta_verification_enforce_business_hours,
            insta_verification_form_channel_id,
            insta_verification_ticket_channel_id,
            insta_verification_log_channel_id,
            support_embed_text,
            support_embed_image_url,
            support_embed_color,
            insta_verification_embed_text,
            insta_verification_embed_image_url,
            insta_verification_embed_color,
            support_staff_role_ids,
            insta_verification_staff_role_ids,
            support_types,
            anti_spam_enabled,
            anti_spam_message_limit,
            anti_spam_window_seconds,
            anti_spam_timeout_minutes,
            anti_spam_delete_messages,
            anti_spam_log,
            anti_link_enabled,
            anti_link_delete_messages,
            anti_link_log,
            anti_link_timeout_minutes,
            anti_link_allowed_domains,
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
            suggestion_channel_id,
            voice_chat_cleanup_enabled,
            voice_chat_cleanup_time,
            slash_enabled_commands,
            command_role_ids,
            anti_bot_enabled,
            warn_limit,
            warn_action,
            default_embed_color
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
    config_obj.default_embed_color = _normalize_embed_color(
        getattr(config_obj, "default_embed_color", config.DEFAULT_EMBED_COLOR)
    )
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
    config_obj.vip_expiry_log_channel_id = max(
        0,
        _coerce_int(config_obj.vip_expiry_log_channel_id, 0),
    )
    config_obj.vip_renewal_log_channel_id = max(
        0,
        _coerce_int(config_obj.vip_renewal_log_channel_id, 0),
    )
    config_obj.vip_expiry_notice_days = sorted(
        {max(1, int(day)) for day in _normalize_ids(config_obj.vip_expiry_notice_days)},
        reverse=True,
    )[:10]
    config_obj.vip_expiry_notice_window_seconds = _clamp_int(
        config_obj.vip_expiry_notice_window_seconds,
        60,
        86400,
    )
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
    config_obj.support_mention_staff = _coerce_bool(
        config_obj.support_mention_staff, True
    )
    config_obj.support_require_close_reason = _coerce_bool(
        config_obj.support_require_close_reason, False
    )
    config_obj.support_lock_to_claimer = _coerce_bool(
        config_obj.support_lock_to_claimer, False
    )
    config_obj.support_business_hours_start = _normalize_hhmm(
        config_obj.support_business_hours_start, "13:00"
    )
    config_obj.support_business_hours_end = _normalize_hhmm(
        config_obj.support_business_hours_end, "23:00"
    )
    config_obj.support_enforce_business_hours = _coerce_bool(
        config_obj.support_enforce_business_hours, False
    )
    config_obj.insta_verification_business_hours_start = _normalize_hhmm(
        getattr(config_obj, "insta_verification_business_hours_start", "13:00"),
        "13:00",
    )
    config_obj.insta_verification_business_hours_end = _normalize_hhmm(
        getattr(config_obj, "insta_verification_business_hours_end", "23:00"),
        "23:00",
    )
    config_obj.insta_verification_enforce_business_hours = _coerce_bool(
        getattr(config_obj, "insta_verification_enforce_business_hours", False),
        False,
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
    config_obj.support_embed_color = _normalize_embed_color(
        getattr(config_obj, "support_embed_color", "#5865f2")
    )
    config_obj.insta_verification_embed_text = str(
        config_obj.insta_verification_embed_text or ""
    ).strip()
    config_obj.insta_verification_embed_image_url = str(
        config_obj.insta_verification_embed_image_url or ""
    ).strip()
    config_obj.insta_verification_embed_color = _normalize_embed_color(
        getattr(config_obj, "insta_verification_embed_color", "#5865f2")
    )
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
    config_obj.anti_link_enabled = _coerce_bool(config_obj.anti_link_enabled, False)
    config_obj.anti_link_delete_messages = _coerce_bool(
        config_obj.anti_link_delete_messages, True
    )
    config_obj.anti_link_log = _coerce_bool(config_obj.anti_link_log, True)
    config_obj.anti_link_timeout_minutes = _clamp_int(
        config_obj.anti_link_timeout_minutes, 0, 1440
    )
    config_obj.anti_link_allowed_domains = _normalize_domains(
        config_obj.anti_link_allowed_domains
    )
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
    config_obj.suggestion_channel_id = max(
        0, _coerce_int(getattr(config_obj, "suggestion_channel_id", 0), 0)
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

    config_obj.command_role_ids = _normalize_command_role_ids(config_obj.command_role_ids)
    config_obj.anti_bot_enabled = _coerce_bool(config_obj.anti_bot_enabled, False)
    config_obj.warn_limit = int(config_obj.warn_limit or config.DEFAULT_WARN_LIMIT)
    config_obj.warn_action = str(config_obj.warn_action or config.DEFAULT_WARN_ACTION)

    logger.info(
        json.dumps(
            {
                "event": "guild_config.update.sql",
                "guild_id": int(guild_id),
                "updates_keys_count": len((updates or {}).keys()),
                "includes_prefix": "prefix" in (updates or {}),
                "includes_language": "language" in (updates or {}),
                "includes_castigo_role_id": "castigo_role_id" in (updates or {}),
            },
            ensure_ascii=True,
        )
    )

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
            vip_expiry_log_channel_id = ?,
            vip_renewal_log_channel_id = ?,
            vip_expiry_notice_days = ?,
            vip_expiry_notice_window_seconds = ?,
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
            support_mention_staff = ?,
            support_require_close_reason = ?,
            support_lock_to_claimer = ?,
            support_business_hours_start = ?,
            support_business_hours_end = ?,
            support_enforce_business_hours = ?,
            insta_verification_business_hours_start = ?,
            insta_verification_business_hours_end = ?,
            insta_verification_enforce_business_hours = ?,
            insta_verification_form_channel_id = ?,
            insta_verification_ticket_channel_id = ?,
            insta_verification_log_channel_id = ?,
            support_embed_text = ?,
            support_embed_image_url = ?,
            support_embed_color = ?,
            insta_verification_embed_text = ?,
            insta_verification_embed_image_url = ?,
            insta_verification_embed_color = ?,
            support_staff_role_ids = ?,
            insta_verification_staff_role_ids = ?,
            support_types = ?,
            anti_spam_enabled = ?,
            anti_spam_message_limit = ?,
            anti_spam_window_seconds = ?,
            anti_spam_timeout_minutes = ?,
            anti_spam_delete_messages = ?,
            anti_spam_log = ?,
            anti_link_enabled = ?,
            anti_link_delete_messages = ?,
            anti_link_log = ?,
            anti_link_timeout_minutes = ?,
            anti_link_allowed_domains = ?,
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
            suggestion_channel_id = ?,
            voice_chat_cleanup_enabled = ?,
            voice_chat_cleanup_time = ?,
            slash_enabled_commands = ?,
            command_role_ids = ?,
            anti_bot_enabled = ?,
            warn_limit = ?,
            warn_action = ?,
            default_embed_color = ?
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
            int(config_obj.vip_expiry_log_channel_id),
            int(config_obj.vip_renewal_log_channel_id),
            json.dumps(config_obj.vip_expiry_notice_days),
            int(config_obj.vip_expiry_notice_window_seconds),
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
            1 if config_obj.support_mention_staff else 0,
            1 if config_obj.support_require_close_reason else 0,
            1 if config_obj.support_lock_to_claimer else 0,
            str(config_obj.support_business_hours_start or "13:00"),
            str(config_obj.support_business_hours_end or "23:00"),
            1 if config_obj.support_enforce_business_hours else 0,
            str(getattr(config_obj, "insta_verification_business_hours_start", "13:00") or "13:00"),
            str(getattr(config_obj, "insta_verification_business_hours_end", "23:00") or "23:00"),
            1 if getattr(config_obj, "insta_verification_enforce_business_hours", False) else 0,
            int(config_obj.insta_verification_form_channel_id),
            int(config_obj.insta_verification_ticket_channel_id),
            int(config_obj.insta_verification_log_channel_id),
            str(config_obj.support_embed_text or ""),
            str(config_obj.support_embed_image_url or ""),
            str(config_obj.support_embed_color or "#5865f2"),
            str(config_obj.insta_verification_embed_text or ""),
            str(config_obj.insta_verification_embed_image_url or ""),
            str(config_obj.insta_verification_embed_color or "#5865f2"),
            json.dumps(config_obj.support_staff_role_ids),
            json.dumps(config_obj.insta_verification_staff_role_ids),
            json.dumps(config_obj.support_types),
            1 if config_obj.anti_spam_enabled else 0,
            int(config_obj.anti_spam_message_limit),
            int(config_obj.anti_spam_window_seconds),
            int(config_obj.anti_spam_timeout_minutes),
            1 if config_obj.anti_spam_delete_messages else 0,
            1 if config_obj.anti_spam_log else 0,
            1 if config_obj.anti_link_enabled else 0,
            1 if config_obj.anti_link_delete_messages else 0,
            1 if config_obj.anti_link_log else 0,
            int(config_obj.anti_link_timeout_minutes),
            json.dumps(_normalize_domains(config_obj.anti_link_allowed_domains)),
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
            int(getattr(config_obj, "suggestion_channel_id", 0)),
            1 if config_obj.voice_chat_cleanup_enabled else 0,
            str(config_obj.voice_chat_cleanup_time or "03:00"),
            json.dumps(config_obj.slash_enabled_commands),
            json.dumps(config_obj.command_role_ids),
            1 if config_obj.anti_bot_enabled else 0,
            int(config_obj.warn_limit),
            str(config_obj.warn_action),
            str(config_obj.default_embed_color or "#5865f2"),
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
