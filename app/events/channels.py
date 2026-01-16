import asyncio
import time

import discord

import config
from app.bot_instance import bot
from app.discord_helpers import LOGS_CANAIS, ensure_log_channel, inviter_text

_recent_channel_creates: dict[int, float] = {}
_channel_audit_cache: dict[tuple[int, int, int], tuple[discord.User, float]] = {}


def _mark_channel_created(channel_id: int) -> None:
    _recent_channel_creates[channel_id] = time.time()


def _is_recent_create(channel_id: int, window_seconds: int = 20) -> bool:
    now = time.time()
    created_at = _recent_channel_creates.get(channel_id)
    if created_at is None:
        return False
    if now - created_at <= window_seconds:
        return True
    _recent_channel_creates.pop(channel_id, None)
    return False


def _audit_action_key(action) -> int | str:
    value = getattr(action, "value", None)
    if value is not None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return str(value)
    try:
        return int(action)
    except (TypeError, ValueError):
        return str(action)


def _get_channel_audit_cache(key: tuple[int, int, int]):
    ttl = max(0, int(config.CHANNEL_AUDIT_CACHE_SECONDS))
    if ttl == 0:
        return None
    cached = _channel_audit_cache.get(key)
    if not cached:
        return None
    user, ts = cached
    if time.time() - ts <= ttl:
        return user
    _channel_audit_cache.pop(key, None)
    return None


def _set_channel_audit_cache(key: tuple[int, int, int], user: discord.User):
    ttl = max(0, int(config.CHANNEL_AUDIT_CACHE_SECONDS))
    if ttl == 0:
        return
    _channel_audit_cache[key] = (user, time.time())
    if len(_channel_audit_cache) > 200:
        cutoff = time.time() - ttl
        for cache_key, (_, ts) in list(_channel_audit_cache.items()):
            if ts < cutoff:
                _channel_audit_cache.pop(cache_key, None)

def _can_view_audit_log(guild: discord.Guild) -> bool:
    me = guild.me or guild.get_member(bot.user.id) if bot.user else None
    return bool(me and me.guild_permissions.view_audit_log)


async def _find_channel_moderator(guild: discord.Guild, channel_id: int, action: discord.AuditLogAction):
    if not _can_view_audit_log(guild):
        return None
    cache_key = (guild.id, channel_id, _audit_action_key(action))
    cached = _get_channel_audit_cache(cache_key)
    if cached:
        return cached
    for _ in range(3):
        try:
            async for entry in guild.audit_logs(limit=10, action=action):
                if entry.target and entry.target.id == channel_id:
                    age = (discord.utils.utcnow() - entry.created_at).total_seconds()
                    if age <= 30:
                        _set_channel_audit_cache(cache_key, entry.user)
                        return entry.user
        except discord.Forbidden:
            return None
        await asyncio.sleep(1)
    return None


def _channel_type_label(channel: discord.abc.GuildChannel) -> str:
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


def _truncate(text: str | None, limit: int = 80) -> str:
    value = text or "Sem conteudo"
    if len(value) <= limit:
        return value
    return f"{value[: limit - 3]}..."


def _nsfw_value(channel: discord.abc.GuildChannel):
    if hasattr(channel, "is_nsfw"):
        try:
            return channel.is_nsfw()
        except (discord.HTTPException, AttributeError):
            return None
    return getattr(channel, "nsfw", None)


def _channel_changes(before: discord.abc.GuildChannel, after: discord.abc.GuildChannel) -> list[str]:
    changes: list[str] = []
    if before.name != after.name:
        changes.append(f"nome: {before.name} -> {after.name}")

    before_topic = getattr(before, "topic", None)
    after_topic = getattr(after, "topic", None)
    if before_topic != after_topic:
        changes.append(f"topico: {_truncate(before_topic)} -> {_truncate(after_topic)}")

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

    before_cat = before.category.name if before.category else "Sem categoria"
    after_cat = after.category.name if after.category else "Sem categoria"
    if before.category_id != after.category_id:
        changes.append(f"categoria: {before_cat} -> {after_cat}")

    if getattr(before, "overwrites", None) != getattr(after, "overwrites", None):
        changes.append("permissoes: alteradas")

    return changes


@bot.listen("on_guild_channel_create")
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    _mark_channel_created(channel.id)
    channel_logs = await ensure_log_channel(channel.guild, LOGS_CANAIS)
    if channel_logs is None:
        return
    moderator = await _find_channel_moderator(channel.guild, channel.id, discord.AuditLogAction.channel_create)
    embed = discord.Embed(
        title="Canal criado",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Canal:", value=f"{channel.mention} ({channel.id})", inline=False)
    embed.add_field(name="Tipo:", value=_channel_type_label(channel), inline=False)
    if channel.category:
        embed.add_field(name="Categoria:", value=channel.category.name, inline=False)
    embed.add_field(name="Moderador:", value=inviter_text(moderator) if moderator else "Desconhecido", inline=False)
    await channel_logs.send(embed=embed)


@bot.listen("on_guild_channel_delete")
async def on_guild_channel_delete(channel: discord.abc.GuildChannel):
    channel_logs = await ensure_log_channel(channel.guild, LOGS_CANAIS)
    if channel_logs is None:
        return
    moderator = await _find_channel_moderator(channel.guild, channel.id, discord.AuditLogAction.channel_delete)
    embed = discord.Embed(
        title="Canal deletado",
        color=discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Canal:", value=f"#{channel.name} ({channel.id})", inline=False)
    embed.add_field(name="Tipo:", value=_channel_type_label(channel), inline=False)
    if channel.category:
        embed.add_field(name="Categoria:", value=channel.category.name, inline=False)
    embed.add_field(name="Moderador:", value=inviter_text(moderator) if moderator else "Desconhecido", inline=False)
    await channel_logs.send(embed=embed)


@bot.listen("on_guild_channel_update")
async def on_guild_channel_update(before: discord.abc.GuildChannel, after: discord.abc.GuildChannel):
    changes = _channel_changes(before, after)
    if not changes:
        return
    if after.id == config.MEMBER_TOPIC_CHANNEL_ID and all(change.startswith("topico:") for change in changes):
        return
    moderator = await _find_channel_moderator(after.guild, after.id, discord.AuditLogAction.channel_update)
    if changes == ["permissoes: alteradas"]:
        if moderator is None or _is_recent_create(after.id, window_seconds=120):
            return
    channel_logs = await ensure_log_channel(after.guild, LOGS_CANAIS)
    if channel_logs is None:
        return
    embed = discord.Embed(
        title="Canal atualizado",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Canal:", value=f"{after.mention} ({after.id})", inline=False)
    embed.add_field(name="Tipo:", value=_channel_type_label(after), inline=False)
    embed.add_field(name="Alteracoes:", value="\n".join(changes), inline=False)
    embed.add_field(name="Moderador:", value=inviter_text(moderator) if moderator else "Desconhecido", inline=False)
    await channel_logs.send(embed=embed)
