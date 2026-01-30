import asyncio
import time
from collections import deque

import discord

import config
from app.bot_instance import bot
from app.discord_helpers import log_punishment
from app.utils import user_tag
from utils.permissions import can_manage_messages, is_admin

MEDIA_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".bmp",
    ".tiff",
    ".heic",
    ".mp4",
    ".mov",
    ".webm",
    ".mkv",
    ".avi",
    ".m4v",
)
_INSTA_REACTION_ATTEMPTS: dict[int, float] = {}
_INSTA_REACTION_UNAVAILABLE: set[int] = set()
_SPAM_BUCKETS: dict[tuple[int, int], deque[float]] = {}
_SPAM_LAST_ACTION: dict[tuple[int, int], float] = {}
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


def _is_media_attachment(attachment: discord.Attachment) -> bool:
    content_type = (attachment.content_type or "").lower()
    if content_type.startswith(("image/", "video/")):
        return True
    if attachment.width and attachment.height:
        return True
    name = (attachment.filename or "").lower()
    return name.endswith(MEDIA_EXTENSIONS)


def _has_media(message: discord.Message) -> bool:
    if any(_is_media_attachment(att) for att in message.attachments):
        return True
    for embed in message.embeds:
        if _embed_has_media(embed):
            return True
    return False


def _embed_has_media(embed: discord.Embed) -> bool:
    if embed.image and embed.image.url:
        return True
    if embed.thumbnail and embed.thumbnail.url:
        return True
    if embed.video and embed.video.url:
        return True
    if embed.type in {"image", "video"} and embed.url:
        return True
    return False


def _has_reaction(message: discord.Message, emoji_id: int) -> bool:
    for reaction in message.reactions:
        emoji = reaction.emoji
        if isinstance(emoji, (discord.Emoji, discord.PartialEmoji)) and emoji.id == emoji_id:
            return True
    return False


def _get_config_value(guild_config, name: str, default):
    value = getattr(guild_config, name, None)
    return default if value is None else value


def _clamp_int(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, int(value)))


def _get_int_attr(obj, name: str, default: int = 0) -> int:
    return int(getattr(obj, name, default) or default)


def _get_float_attr(obj, name: str, default: float = 0.0) -> float:
    return float(getattr(obj, name, default) or default)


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


def _ensure_spam_bucket(key: tuple[int, int]) -> deque[float]:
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


def _get_insta_emoji_ids(guild_config):
    emoji_ids = getattr(guild_config, "insta_reaction_emoji_ids", None)
    if not emoji_ids:
        return getattr(config, "DEFAULT_INSTA_REACTION_EMOJI_IDS", [])
    return emoji_ids


def _get_insta_emoji_id_ints(guild_config) -> list[int]:
    return [int(emoji_id) for emoji_id in _get_insta_emoji_ids(guild_config)]


def _prune_insta_attempts(now: float, min_interval: int, cache_max: int) -> None:
    cache_max = max(100, int(cache_max))
    if len(_INSTA_REACTION_ATTEMPTS) <= cache_max:
        return
    cutoff = now - max(min_interval * 3, 30)
    for key, ts in list(_INSTA_REACTION_ATTEMPTS.items()):
        if ts < cutoff:
            _INSTA_REACTION_ATTEMPTS.pop(key, None)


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
    bucket = _ensure_spam_bucket(key)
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


def _should_attempt_insta_reactions(
    message_id: int, min_interval_seconds: int, cache_max: int
) -> bool:
    now = time.monotonic()
    min_interval = max(0, int(min_interval_seconds))
    last = _INSTA_REACTION_ATTEMPTS.get(message_id)
    if last and now - last < min_interval:
        return False
    _INSTA_REACTION_ATTEMPTS[message_id] = now
    _prune_insta_attempts(now, min_interval, cache_max)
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


async def maybe_add_insta_reactions(message: discord.Message, guild_config) -> None:
    channel_ids = _get_insta_channel_ids(guild_config)
    if not channel_ids or message.channel.id not in channel_ids:
        return
    if not _has_media(message):
        return
    min_interval = _get_int_attr(guild_config, "insta_reaction_min_interval_seconds")
    cache_max = _get_int_attr(guild_config, "insta_reaction_cache_max")
    if not _should_attempt_insta_reactions(message.id, min_interval, cache_max):
        return
    delay_seconds = _get_float_attr(guild_config, "insta_reaction_delay_seconds")
    delay_seconds = max(0.0, delay_seconds)
    attempts = 0
    for emoji_id_int in _get_insta_emoji_id_ints(guild_config):
        if emoji_id_int in _INSTA_REACTION_UNAVAILABLE:
            continue
        if _has_reaction(message, emoji_id_int):
            continue
        if attempts and delay_seconds:
            await asyncio.sleep(delay_seconds)
        attempts += 1
        emoji = message.guild.get_emoji(emoji_id_int) or bot.get_emoji(emoji_id_int)
        reaction = emoji or discord.PartialEmoji(name=f"emoji_{emoji_id_int}", id=emoji_id_int)
        try:
            await message.add_reaction(reaction)
        except discord.Forbidden:
            continue
        except discord.HTTPException as exc:
            if getattr(exc, "code", None) == 10014:
                _INSTA_REACTION_UNAVAILABLE.add(emoji_id_int)
            continue
