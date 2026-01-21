import asyncio
import json
import time
import threading

import config
from db import database
from db.models import DEFAULT_ENABLED_MODULES, GuildConfig

CACHE_TTL_SECONDS = 60
_cache: dict[int, tuple[GuildConfig, float]] = {}
_cache_lock = threading.Lock()

_ALLOWED_MODULES = set(DEFAULT_ENABLED_MODULES)


def _sql_literal(value) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple, dict)):
        value = json.dumps(value)
    return "'" + str(value).replace("'", "''") + "'"


def init_guild_config_table() -> None:
    columns = [
        ("guild_id", "INTEGER PRIMARY KEY", None),
        ("prefix", "TEXT NOT NULL", config.DEFAULT_PREFIX),
        ("language", "TEXT NOT NULL", config.DEFAULT_LANGUAGE),
        ("log_channel_id", "INTEGER NOT NULL", config.DEFAULT_LOG_CHANNEL_ID),
        ("command_channel_id", "INTEGER NOT NULL", config.DEFAULT_COMMAND_CHANNEL_ID),
        ("welcome_channel_id", "INTEGER NOT NULL", config.DEFAULT_WELCOME_CHANNEL_ID),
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
        ("castigo_role_name", "TEXT NOT NULL", config.DEFAULT_CASTIGO_ROLE_NAME),
        ("muted_role_name", "TEXT NOT NULL", config.DEFAULT_MUTED_ROLE_NAME),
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
        ("anti_spam_enabled", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_ENABLED),
        ("anti_spam_message_limit", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_MESSAGE_LIMIT),
        ("anti_spam_window_seconds", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_WINDOW_SECONDS),
        ("anti_spam_timeout_minutes", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES),
        ("anti_spam_delete_messages", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_DELETE_MESSAGES),
        ("anti_spam_log", "INTEGER NOT NULL", config.DEFAULT_ANTI_SPAM_LOG),
        ("anti_crash_enabled", "INTEGER NOT NULL", config.DEFAULT_ANTI_CRASH_ENABLED),
        ("anti_crash_log", "INTEGER NOT NULL", config.DEFAULT_ANTI_CRASH_LOG),
        ("min_account_age_enabled", "INTEGER NOT NULL", config.DEFAULT_MIN_ACCOUNT_AGE_ENABLED),
        ("min_account_age_days", "INTEGER NOT NULL", config.DEFAULT_MIN_ACCOUNT_AGE_DAYS),
        ("command_role_ids", "TEXT NOT NULL", config.DEFAULT_COMMAND_ROLE_IDS),
    ]
    column_defs = []
    for name, sql_type, default in columns:
        if default is None:
            column_defs.append(f"{name} {sql_type}")
        else:
            column_defs.append(f"{name} {sql_type} DEFAULT {_sql_literal(default)}")
    database.execute(
        f"""
        CREATE TABLE IF NOT EXISTS guild_configs (
            {", ".join(column_defs)}
        )
        """
    )
    existing = {row[1] for row in database.fetchall("PRAGMA table_info(guild_configs)")}
    for name, sql_type, default in columns:
        if name in existing:
            continue
        if default is None:
            definition = f"{name} {sql_type}"
        else:
            definition = f"{name} {sql_type} DEFAULT {_sql_literal(default)}"
        database.execute(f"ALTER TABLE guild_configs ADD COLUMN {definition}")


def _coerce_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _coerce_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return default


def _clamp_int(value, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, _coerce_int(value, minimum)))


def _normalize_ids(values) -> list[int]:
    ids = []
    for value in values or []:
        raw = str(value).strip()
        if not raw:
            continue
        if raw.isdigit():
            ids.append(int(raw))
    return sorted(set(ids))


def _normalize_modules(values, default_to_all: bool) -> list[str]:
    modules = []
    for value in values or []:
        name = str(value).strip().lower()
        if name in _ALLOWED_MODULES and name not in modules:
            modules.append(name)
    if not modules and default_to_all:
        return list(DEFAULT_ENABLED_MODULES)
    return modules


def _deserialize_json_list(value, default):
    if value is None:
        return list(default)
    if isinstance(value, (list, tuple, set)):
        return list(value)
    try:
        loaded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return list(default)
    if isinstance(loaded, list):
        return loaded
    return list(default)


def _deserialize_json_dict(value, default):
    if value is None:
        return dict(default)
    if isinstance(value, dict):
        return dict(value)
    try:
        loaded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return dict(default)
    if isinstance(loaded, dict):
        return loaded
    return dict(default)


def _normalize_digit_emoji_ids(values) -> dict[str, str]:
    mapping = {}
    if isinstance(values, dict):
        items = values.items()
    elif isinstance(values, (list, tuple)):
        items = values
    else:
        return mapping
    for key, value in items:
        digit = str(key).strip()
        emoji_id = str(value).strip()
        if digit in "0123456789" and emoji_id.isdigit():
            mapping[digit] = emoji_id
    return mapping


def _normalize_command_role_ids(values) -> dict[str, list[int]]:
    normalized = {}
    if not isinstance(values, dict):
        return normalized
    for name, roles in values.items():
        key = str(name).strip()
        if not key:
            continue
        normalized[key] = _normalize_ids(roles)
    return normalized


def _build_default_config(guild_id: int) -> GuildConfig:
    return GuildConfig(
        guild_id=guild_id,
        prefix=config.DEFAULT_PREFIX,
        language=config.DEFAULT_LANGUAGE,
        log_channel_id=config.DEFAULT_LOG_CHANNEL_ID,
        command_channel_id=config.DEFAULT_COMMAND_CHANNEL_ID,
        welcome_channel_id=config.DEFAULT_WELCOME_CHANNEL_ID,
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
        castigo_role_name=str(config.DEFAULT_CASTIGO_ROLE_NAME or "").strip() or "Castigo",
        muted_role_name=str(config.DEFAULT_MUTED_ROLE_NAME or "").strip() or "mutadokkkj",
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
        anti_spam_enabled=_coerce_bool(config.DEFAULT_ANTI_SPAM_ENABLED, True),
        anti_spam_message_limit=config.DEFAULT_ANTI_SPAM_MESSAGE_LIMIT,
        anti_spam_window_seconds=config.DEFAULT_ANTI_SPAM_WINDOW_SECONDS,
        anti_spam_timeout_minutes=config.DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES,
        anti_spam_delete_messages=_coerce_bool(config.DEFAULT_ANTI_SPAM_DELETE_MESSAGES, True),
        anti_spam_log=_coerce_bool(config.DEFAULT_ANTI_SPAM_LOG, True),
        anti_crash_enabled=_coerce_bool(config.DEFAULT_ANTI_CRASH_ENABLED, True),
        anti_crash_log=_coerce_bool(config.DEFAULT_ANTI_CRASH_LOG, True),
        min_account_age_enabled=_coerce_bool(config.DEFAULT_MIN_ACCOUNT_AGE_ENABLED, False),
        min_account_age_days=_coerce_int(config.DEFAULT_MIN_ACCOUNT_AGE_DAYS, 0),
        command_role_ids=_normalize_command_role_ids(config.DEFAULT_COMMAND_ROLE_IDS),
    )


def _row_to_config(row) -> GuildConfig:
    (
        guild_id,
        prefix,
        language,
        log_channel_id,
        command_channel_id,
        welcome_channel_id,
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
        castigo_role_name,
        muted_role_name,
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
        anti_spam_enabled,
        anti_spam_message_limit,
        anti_spam_window_seconds,
        anti_spam_timeout_minutes,
        anti_spam_delete_messages,
        anti_spam_log,
        anti_crash_enabled,
        anti_crash_log,
        min_account_age_enabled,
        min_account_age_days,
        command_role_ids,
    ) = row
    config_obj = GuildConfig(
        guild_id=int(guild_id),
        prefix=str(prefix),
        language=str(language),
        log_channel_id=_coerce_int(log_channel_id, 0),
        command_channel_id=_coerce_int(command_channel_id, 0),
        welcome_channel_id=_coerce_int(welcome_channel_id, 0),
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
        castigo_role_name=str(castigo_role_name or "").strip() or "Castigo",
        muted_role_name=str(muted_role_name or "").strip() or "mutadokkkj",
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
        anti_spam_enabled=_coerce_bool(anti_spam_enabled, True),
        anti_spam_message_limit=_coerce_int(anti_spam_message_limit, 6),
        anti_spam_window_seconds=_coerce_int(anti_spam_window_seconds, 10),
        anti_spam_timeout_minutes=_coerce_int(anti_spam_timeout_minutes, 2),
        anti_spam_delete_messages=_coerce_bool(anti_spam_delete_messages, True),
        anti_spam_log=_coerce_bool(anti_spam_log, True),
        anti_crash_enabled=_coerce_bool(anti_crash_enabled, True),
        anti_crash_log=_coerce_bool(anti_crash_log, True),
        min_account_age_enabled=_coerce_bool(min_account_age_enabled, False),
        min_account_age_days=_coerce_int(min_account_age_days, 0),
        command_role_ids=_normalize_command_role_ids(
            _deserialize_json_dict(command_role_ids, {})
        ),
    )
    return config_obj


def _set_cache(config_obj: GuildConfig) -> None:
    with _cache_lock:
        _cache[config_obj.guild_id] = (config_obj, time.monotonic())


def _get_cached(guild_id: int) -> GuildConfig | None:
    with _cache_lock:
        cached = _cache.get(int(guild_id))
    if not cached:
        return None
    config_obj, ts = cached
    if time.monotonic() - ts <= CACHE_TTL_SECONDS:
        return config_obj
    with _cache_lock:
        _cache.pop(int(guild_id), None)
    return None


def invalidate_guild_cache(guild_id: int) -> None:
    with _cache_lock:
        _cache.pop(int(guild_id), None)


def _insert_config(config_obj: GuildConfig) -> None:
    database.execute(
        """
        INSERT OR IGNORE INTO guild_configs (
            guild_id,
            prefix,
            language,
            log_channel_id,
            command_channel_id,
            welcome_channel_id,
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
            castigo_role_name,
            muted_role_name,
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
            anti_spam_enabled,
            anti_spam_message_limit,
            anti_spam_window_seconds,
            anti_spam_timeout_minutes,
            anti_spam_delete_messages,
            anti_spam_log,
            anti_crash_enabled,
            anti_crash_log,
            min_account_age_enabled,
            min_account_age_days,
            command_role_ids
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(config_obj.guild_id),
            config_obj.prefix,
            config_obj.language,
            int(config_obj.log_channel_id),
            int(config_obj.command_channel_id),
            int(config_obj.welcome_channel_id),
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
            str(config_obj.castigo_role_name or ""),
            str(config_obj.muted_role_name or ""),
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
            1 if config_obj.anti_spam_enabled else 0,
            int(config_obj.anti_spam_message_limit),
            int(config_obj.anti_spam_window_seconds),
            int(config_obj.anti_spam_timeout_minutes),
            1 if config_obj.anti_spam_delete_messages else 0,
            1 if config_obj.anti_spam_log else 0,
            1 if config_obj.anti_crash_enabled else 0,
            1 if config_obj.anti_crash_log else 0,
            1 if config_obj.min_account_age_enabled else 0,
            int(config_obj.min_account_age_days),
            json.dumps(config_obj.command_role_ids),
        ),
    )


def _fetch_config(guild_id: int) -> GuildConfig | None:
    row = database.fetchone(
        """
        SELECT
            guild_id,
            prefix,
            language,
            log_channel_id,
            command_channel_id,
            welcome_channel_id,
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
            castigo_role_name,
            muted_role_name,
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
            anti_spam_enabled,
            anti_spam_message_limit,
            anti_spam_window_seconds,
            anti_spam_timeout_minutes,
            anti_spam_delete_messages,
            anti_spam_log,
            anti_crash_enabled,
            anti_crash_log,
            min_account_age_enabled,
            min_account_age_days,
            command_role_ids
        FROM guild_configs
        WHERE guild_id = ?
        """,
        (int(guild_id),),
    )
    if not row:
        return None
    return _row_to_config(row)


def _ensure_guild_config_sync(guild_id: int) -> GuildConfig:
    cached = _get_cached(guild_id)
    if cached:
        return cached
    config_obj = _fetch_config(guild_id)
    if config_obj is None:
        config_obj = _build_default_config(int(guild_id))
        _insert_config(config_obj)
    _set_cache(config_obj)
    return config_obj


async def get_guild_config(guild_id: int) -> GuildConfig:
    return await asyncio.to_thread(_ensure_guild_config_sync, int(guild_id))


def _update_config_sync(guild_id: int, updates: dict) -> GuildConfig:
    current = _ensure_guild_config_sync(int(guild_id))
    data = current.__dict__.copy()
    data.update(updates or {})
    config_obj = GuildConfig(**data)

    config_obj.prefix = str(config_obj.prefix or "").strip() or config.DEFAULT_PREFIX
    config_obj.language = str(config_obj.language or "").strip() or config.DEFAULT_LANGUAGE
    config_obj.log_channel_id = max(0, _coerce_int(config_obj.log_channel_id, 0))
    config_obj.command_channel_id = max(0, _coerce_int(config_obj.command_channel_id, 0))
    config_obj.welcome_channel_id = max(0, _coerce_int(config_obj.welcome_channel_id, 0))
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
    config_obj.castigo_role_name = (
        str(config_obj.castigo_role_name or "").strip()
        or str(config.DEFAULT_CASTIGO_ROLE_NAME or "").strip()
        or "Castigo"
    )
    config_obj.muted_role_name = (
        str(config_obj.muted_role_name or "").strip()
        or str(config.DEFAULT_MUTED_ROLE_NAME or "").strip()
        or "mutadokkkj"
    )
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
    config_obj.anti_spam_enabled = _coerce_bool(config_obj.anti_spam_enabled, True)
    config_obj.anti_spam_message_limit = _clamp_int(config_obj.anti_spam_message_limit, 2, 50)
    config_obj.anti_spam_window_seconds = _clamp_int(config_obj.anti_spam_window_seconds, 2, 120)
    config_obj.anti_spam_timeout_minutes = _clamp_int(config_obj.anti_spam_timeout_minutes, 0, 1440)
    config_obj.anti_spam_delete_messages = _coerce_bool(config_obj.anti_spam_delete_messages, True)
    config_obj.anti_spam_log = _coerce_bool(config_obj.anti_spam_log, True)
    config_obj.anti_crash_enabled = _coerce_bool(config_obj.anti_crash_enabled, True)
    config_obj.anti_crash_log = _coerce_bool(config_obj.anti_crash_log, True)
    config_obj.min_account_age_enabled = _coerce_bool(config_obj.min_account_age_enabled, False)
    config_obj.min_account_age_days = _clamp_int(config_obj.min_account_age_days, 0, 3650)
    config_obj.command_role_ids = _normalize_command_role_ids(config_obj.command_role_ids)

    database.execute(
        """
        UPDATE guild_configs SET
            prefix = ?,
            language = ?,
            log_channel_id = ?,
            command_channel_id = ?,
            welcome_channel_id = ?,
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
            castigo_role_name = ?,
            muted_role_name = ?,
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
            anti_spam_enabled = ?,
            anti_spam_message_limit = ?,
            anti_spam_window_seconds = ?,
            anti_spam_timeout_minutes = ?,
            anti_spam_delete_messages = ?,
            anti_spam_log = ?,
            anti_crash_enabled = ?,
            anti_crash_log = ?,
            min_account_age_enabled = ?,
            min_account_age_days = ?,
            command_role_ids = ?
        WHERE guild_id = ?
        """,
        (
            config_obj.prefix,
            config_obj.language,
            int(config_obj.log_channel_id),
            int(config_obj.command_channel_id),
            int(config_obj.welcome_channel_id),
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
            str(config_obj.castigo_role_name or ""),
            str(config_obj.muted_role_name or ""),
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
            1 if config_obj.anti_spam_enabled else 0,
            int(config_obj.anti_spam_message_limit),
            int(config_obj.anti_spam_window_seconds),
            int(config_obj.anti_spam_timeout_minutes),
            1 if config_obj.anti_spam_delete_messages else 0,
            1 if config_obj.anti_spam_log else 0,
            1 if config_obj.anti_crash_enabled else 0,
            1 if config_obj.anti_crash_log else 0,
            1 if config_obj.min_account_age_enabled else 0,
            int(config_obj.min_account_age_days),
            json.dumps(config_obj.command_role_ids),
            int(config_obj.guild_id),
        ),
    )
    _set_cache(config_obj)
    return config_obj


async def update_guild_config(guild_id: int, updates: dict) -> GuildConfig:
    return await asyncio.to_thread(_update_config_sync, int(guild_id), updates)
