import asyncio
import time

import discord

from app.discord_helpers import _audit_action_key
from utils.audit import can_view_audit_log
from utils.text import truncate_text

_recent_channel_creates: dict[int, float] = {}
_channel_audit_cache: dict[tuple[int, int, int], tuple[discord.User, float]] = {}


def _normalize_ttl(ttl_seconds: int) -> int:
    return max(0, int(ttl_seconds))


def mark_channel_created(channel_id: int) -> None:
    _recent_channel_creates[channel_id] = time.monotonic()


def is_recent_create(channel_id: int, window_seconds: int = 20) -> bool:
    now = time.monotonic()
    created_at = _recent_channel_creates.get(channel_id)
    if created_at is None:
        return False
    if now - created_at <= window_seconds:
        return True
    _recent_channel_creates.pop(channel_id, None)
    return False


def _get_channel_audit_cache(key: tuple[int, int, int], ttl_seconds: int):
    ttl = _normalize_ttl(ttl_seconds)
    if ttl == 0:
        return None
    cached = _channel_audit_cache.get(key)
    if not cached:
        return None
    user, ts = cached
    if time.monotonic() - ts <= ttl:
        return user
    _channel_audit_cache.pop(key, None)
    return None


def _set_channel_audit_cache(key: tuple[int, int, int], user: discord.User, ttl_seconds: int):
    ttl = _normalize_ttl(ttl_seconds)
    if ttl == 0:
        return
    _channel_audit_cache[key] = (user, time.monotonic())
    if len(_channel_audit_cache) > 200:
        cutoff = time.monotonic() - ttl
        for cache_key, (_, ts) in list(_channel_audit_cache.items()):
            if ts < cutoff:
                _channel_audit_cache.pop(cache_key, None)


async def find_channel_moderator(
    guild: discord.Guild,
    channel_id: int,
    action: discord.AuditLogAction,
    cache_ttl_seconds: int,
):
    if not can_view_audit_log(guild):
        return None
    cache_key = (guild.id, channel_id, _audit_action_key(action))
    cached = _get_channel_audit_cache(cache_key, cache_ttl_seconds)
    if cached:
        return cached
    for _ in range(3):
        try:
            async for entry in guild.audit_logs(limit=10, action=action):
                if entry.target and entry.target.id == channel_id:
                    if _audit_entry_recent(entry, 30):
                        _set_channel_audit_cache(cache_key, entry.user, cache_ttl_seconds)
                        return entry.user
        except discord.Forbidden:
            return None
        await asyncio.sleep(1)
    return None


def channel_type_label(channel: discord.abc.GuildChannel) -> str:
    if isinstance(channel, discord.CategoryChannel):
        return "Categoria"
    if isinstance(channel, discord.TextChannel):
        return "Anuncio" if channel.is_news() else "Texto"
    if isinstance(channel, discord.VoiceChannel):
        return "Voz"
    if isinstance(channel, discord.StageChannel):
        return "Palco"
    if isinstance(channel, discord.ForumChannel):
        return "Forum"
    return channel.__class__.__name__


def _nsfw_value(channel: discord.abc.GuildChannel):
    if hasattr(channel, "is_nsfw"):
        try:
            return channel.is_nsfw()
        except (discord.HTTPException, AttributeError):
            return None
    return getattr(channel, "nsfw", None)


def _category_label(channel: discord.abc.GuildChannel) -> str:
    return channel.category.name if channel and channel.category else "Sem categoria"


def _audit_entry_recent(entry: discord.AuditLogEntry, seconds: int) -> bool:
    age = (discord.utils.utcnow() - entry.created_at).total_seconds()
    return age <= seconds


def channel_changes(before: discord.abc.GuildChannel, after: discord.abc.GuildChannel) -> list[str]:
    changes: list[str] = []
    if before.name != after.name:
        changes.append(f"nome: {before.name} -> {after.name}")

    before_topic = getattr(before, "topic", None)
    after_topic = getattr(after, "topic", None)
    if before_topic != after_topic:
        changes.append(
            "topico: "
            f"{truncate_text(before_topic, 80, 'Sem conteudo')} -> "
            f"{truncate_text(after_topic, 80, 'Sem conteudo')}"
        )

    before_nsfw = _nsfw_value(before)
    after_nsfw = _nsfw_value(after)
    if before_nsfw is not None and before_nsfw != after_nsfw:
        changes.append(f"nsfw: {before_nsfw} -> {after_nsfw}")

    before_slow = getattr(before, "rate_limit_per_user", None)
    after_slow = getattr(after, "rate_limit_per_user", None)
    if before_slow != after_slow and before_slow is not None:
        changes.append(f"slowmode: {before_slow}s -> {after_slow}s")

    before_bitrate = getattr(before, "bitrate", None)
    after_bitrate = getattr(after, "bitrate", None)
    if before_bitrate != after_bitrate and before_bitrate is not None:
        changes.append(f"bitrate: {before_bitrate} -> {after_bitrate}")

    before_limit = getattr(before, "user_limit", None)
    after_limit = getattr(after, "user_limit", None)
    if before_limit != after_limit and before_limit is not None:
        changes.append(f"limite: {before_limit} -> {after_limit}")

    before_cat = _category_label(before)
    after_cat = _category_label(after)
    if before.category_id != after.category_id:
        changes.append(f"categoria: {before_cat} -> {after_cat}")

    if getattr(before, "overwrites", None) != getattr(after, "overwrites", None):
        changes.append("permissoes: alteradas")

    return changes
