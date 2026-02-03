import asyncio
import time
from collections import deque

import discord

import config
from app.bot_instance import bot
from app.discord_helpers import log_punishment
from app.utils import user_tag
from utils.permissions import can_manage_messages, is_admin

_SPAM_BUCKETS: dict[tuple[int, int], deque[float]] = {}
_SPAM_LAST_ACTION: dict[tuple[int, int], float] = {}
_SPAM_LAST_PRUNE = 0.0
_TEXT_MUTE_EXPIRY: dict[tuple[int, int, int], float] = {}
_TEXT_MUTE_STATE: dict[tuple[int, int, int], dict[str, object]] = {}
_TEXT_MUTE_TASKS: dict[tuple[int, int, int], asyncio.Task] = {}
_TEXT_MUTE_ATTRS = (
    "send_messages",
    "add_reactions",
    "create_public_threads",
    "create_private_threads",
    "send_messages_in_threads",
)
_SKIP_DELETE_LOG_IDS: dict[int, float] = {}


def mark_skip_delete(message_id: int) -> None:
    _SKIP_DELETE_LOG_IDS[message_id] = time.monotonic()


def should_skip_delete_log(message_id: int, window_seconds: int = 30) -> bool:
    delete_ts = _SKIP_DELETE_LOG_IDS.pop(message_id, None)
    if delete_ts and time.monotonic() - delete_ts < window_seconds:
        return True
    return False


def _get_config_value(guild_config, name: str, default):
    value = getattr(guild_config, name, None)
    return default if value is None else value


def _clamp_int(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, int(value)))


def _get_int_attr(obj, name: str, default: int = 0) -> int:
    return int(getattr(obj, name, default) or default)


def _get_config_int(guild_config, name: str, default: int) -> int:
    return int(_get_config_value(guild_config, name, default) or default)


def _get_config_bool(guild_config, name: str, default: bool) -> bool:
    return bool(_get_config_value(guild_config, name, default))


def _get_message_delete_flag(guild_config) -> bool:
    return _get_config_bool(
        guild_config, "anti_spam_delete_messages", config.DEFAULT_ANTI_SPAM_DELETE_MESSAGES
    )


def _get_log_enabled_flag(guild_config) -> bool:
    return _get_config_bool(guild_config, "anti_spam_log", config.DEFAULT_ANTI_SPAM_LOG)


def _clear_spam_bucket(bucket: deque[float]) -> None:
    bucket.clear()


def _update_spam_bucket(bucket: deque[float], now: float, window: int) -> None:
    while bucket and now - bucket[0] > window:
        bucket.popleft()
    bucket.append(now)


def _spam_cooldown_seconds(window: int) -> float:
    return max(5.0, float(window))


def _should_apply_timeout(now: float, last_action: float, window: int) -> bool:
    return now - last_action >= _spam_cooldown_seconds(window)


def _should_skip_anti_spam(message: discord.Message, guild_config) -> bool:
    if not isinstance(message.author, discord.Member):
        return True
    if is_admin(message.author, guild_config) or can_manage_messages(message.author, guild_config):
        return True
    return False


def _resolve_chat_channel(channel: discord.abc.GuildChannel | None):
    if isinstance(channel, discord.Thread):
        parent = channel.parent
        if isinstance(parent, discord.TextChannel):
            return parent
        return None
    if isinstance(channel, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel)):
        return channel
    return None


def _prune_spam_buckets(now: float, window: int) -> None:
    global _SPAM_LAST_PRUNE
    if now - _SPAM_LAST_PRUNE < max(30, window):
        return
    cutoff = now - max(window * 2, 30)
    for key, bucket in list(_SPAM_BUCKETS.items()):
        if not bucket or bucket[-1] < cutoff:
            _SPAM_BUCKETS.pop(key, None)
            _SPAM_LAST_ACTION.pop(key, None)
    _SPAM_LAST_PRUNE = now


def _ensure_spam_bucket(key: tuple[int, int], now: float, window: int) -> deque[float]:
    if len(_SPAM_BUCKETS) > 5000:
        _prune_spam_buckets(now, window)
    bucket = _SPAM_BUCKETS.get(key)
    if bucket is None:
        bucket = deque()
        _SPAM_BUCKETS[key] = bucket
    return bucket


def _get_insta_channel_ids(guild_config) -> set[int]:
    default_boys = _get_int_attr(config, "DEFAULT_INSTA_BOYS_CHANNEL_ID")
    default_girls = _get_int_attr(config, "DEFAULT_INSTA_GIRLS_CHANNEL_ID")
    channel_ids = {
        _get_int_attr(guild_config, "insta_boys_channel_id") or default_boys,
        _get_int_attr(guild_config, "insta_girls_channel_id") or default_girls,
    }
    channel_ids.discard(0)
    return channel_ids


def get_insta_channel_ids(guild_config) -> set[int]:
    return _get_insta_channel_ids(guild_config)


def is_insta_channel(message: discord.Message, guild_config) -> bool:
    channel_ids = _get_insta_channel_ids(guild_config)
    return bool(channel_ids) and message.channel.id in channel_ids


async def _text_mute_watcher(guild_id: int, channel_id: int, member_id: int):
    key = (guild_id, channel_id, member_id)
    try:
        while True:
            expiry = _TEXT_MUTE_EXPIRY.get(key)
            if not expiry:
                return
            wait = expiry - time.monotonic()
            if wait > 0:
                await asyncio.sleep(min(wait, 5))
                continue
            break
        guild = bot.get_guild(guild_id)
        if guild is None:
            return
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel)):
            return
        member = guild.get_member(member_id)
        if member is None:
            return
        prev = _TEXT_MUTE_STATE.pop(key, {})
        overwrite = channel.overwrites_for(member)
        changed = False
        for attr, old_value in prev.items():
            if hasattr(overwrite, attr) and getattr(overwrite, attr) is False:
                setattr(overwrite, attr, old_value)
                changed = True
        if changed:
            await channel.set_permissions(member, overwrite=overwrite, reason="Anti-spam expirado")
    finally:
        _TEXT_MUTE_EXPIRY.pop(key, None)
        _TEXT_MUTE_TASKS.pop(key, None)


async def _apply_text_mute(message: discord.Message, minutes: int) -> tuple[bool, str]:
    if minutes <= 0:
        return False, "bloqueio_desativado"
    channel = _resolve_chat_channel(message.channel)
    if channel is None or message.guild is None:
        return False, "canal_invalido"
    me = message.guild.me
    if me is None:
        return False, "bot_indisponivel"
    perms = channel.permissions_for(me)
    if not (perms.manage_channels or perms.administrator):
        return False, "sem_permissao"

    key = (message.guild.id, channel.id, message.author.id)
    now = time.monotonic()
    duration = max(1, int(minutes)) * 60
    current_expiry = _TEXT_MUTE_EXPIRY.get(key, 0.0)
    _TEXT_MUTE_EXPIRY[key] = max(current_expiry, now) + duration

    if key in _TEXT_MUTE_STATE:
        return True, "ja_aplicado"
    overwrite = channel.overwrites_for(message.author)
    prev = {attr: getattr(overwrite, attr) for attr in _TEXT_MUTE_ATTRS if hasattr(overwrite, attr)}
    _TEXT_MUTE_STATE[key] = prev
    for attr in prev:
        setattr(overwrite, attr, False)
    try:
        await channel.set_permissions(message.author, overwrite=overwrite, reason="Anti-spam (texto)")
    except (discord.Forbidden, discord.HTTPException):
        _TEXT_MUTE_STATE.pop(key, None)
        return False, "erro_permissao"
    if key not in _TEXT_MUTE_TASKS:
        _TEXT_MUTE_TASKS[key] = asyncio.create_task(
            _text_mute_watcher(message.guild.id, channel.id, message.author.id)
        )
    return True, "aplicado"


async def handle_anti_spam(message: discord.Message, guild_config) -> bool:
    enabled = _get_config_bool(
        guild_config, "anti_spam_enabled", config.DEFAULT_ANTI_SPAM_ENABLED
    )
    if not enabled:
        return False
    if _should_skip_anti_spam(message, guild_config):
        return False

    limit = _get_config_int(
        guild_config, "anti_spam_message_limit", config.DEFAULT_ANTI_SPAM_MESSAGE_LIMIT
    )
    window = _get_config_int(
        guild_config, "anti_spam_window_seconds", config.DEFAULT_ANTI_SPAM_WINDOW_SECONDS
    )
    timeout_minutes = _get_config_int(
        guild_config, "anti_spam_timeout_minutes", config.DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES
    )
    delete_messages = _get_message_delete_flag(guild_config)
    log_enabled = _get_log_enabled_flag(guild_config)

    limit = _clamp_int(limit, 2, 50)
    window = _clamp_int(window, 2, 120)

    now = time.monotonic()
    key = (message.guild.id, message.author.id)
    bucket = _ensure_spam_bucket(key, now, window)
    _update_spam_bucket(bucket, now, window)
    if len(bucket) <= limit:
        return False

    last_action = _SPAM_LAST_ACTION.get(key, 0.0)
    if not _should_apply_timeout(now, last_action, window):
        return True
    _SPAM_LAST_ACTION[key] = now
    _clear_spam_bucket(bucket)

    if delete_messages:
        try:
            await message.delete()
            mark_skip_delete(message.id)
        except (discord.Forbidden, discord.HTTPException):
            pass

    muted, reason = await _apply_text_mute(message, timeout_minutes)

    if log_enabled:
        title = "Anti-spam acionado"
        description = _build_spam_log_description(
            message, limit, window, timeout_minutes, muted, reason
        )
        await log_punishment(
            message.guild, title, discord.Color.orange(), description, guild_config=guild_config
        )
    return True


def _build_spam_log_description(
    message: discord.Message,
    limit: int,
    window: int,
    timeout_minutes: int,
    muted: bool,
    reason: str,
) -> str:
    return (
        f"{message.author.mention} ({user_tag(message.author)})\n"
        f"Canal: {message.channel.mention}\n"
        f"Limite: {limit} msgs/{window}s\n"
        f"Bloqueio chat: {timeout_minutes} min\n"
        f"Aplicado: {'sim' if muted else 'nao'}\n"
        f"Motivo: {reason}"
    )
