import discord

from app.bot_instance import bot
from app.discord_helpers import LOGS_CANAIS, LOGS_VIP, ensure_log_channel
from app.events.channel_helpers import (
    channel_changes,
    channel_type_label,
    find_channel_moderator,
    is_recent_create,
    mark_channel_created,
)
from app.utils import get_inviter_text
from db.repositories import get_guild_config


def _build_channel_embed(title: str, color: discord.Color) -> discord.Embed:
    return discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )


def _vip_call_category_ids(guild_config) -> set[int]:
    raw_settings = getattr(guild_config, "vip_settings", {}) or {}
    if not isinstance(raw_settings, dict):
        return set()
    category_ids: set[int] = set()
    for cfg in raw_settings.values():
        if not isinstance(cfg, dict):
            continue
        try:
            cid = int(cfg.get("call_category_id") or 0)
        except (TypeError, ValueError):
            cid = 0
        if cid > 0:
            category_ids.add(cid)
    return category_ids


def _is_vip_channel(channel: discord.abc.GuildChannel, guild_config) -> bool:
    category_id = int(getattr(channel, "category_id", 0) or 0)
    if category_id <= 0:
        return False
    return category_id in _vip_call_category_ids(guild_config)


async def _get_channel_logs(guild: discord.Guild, guild_config):
    return await ensure_log_channel(guild, LOGS_CANAIS, guild_config=guild_config)


async def _get_log_target(channel: discord.abc.GuildChannel, guild_config):
    log_name = LOGS_VIP if _is_vip_channel(channel, guild_config) else LOGS_CANAIS
    return await ensure_log_channel(channel.guild, log_name, guild_config=guild_config)


def _get_channel_audit_cache_seconds(guild_config) -> int:
    return int(getattr(guild_config, "channel_audit_cache_seconds", 0) or 0)


def _moderator_text(moderator: discord.User | None) -> str:
    return get_inviter_text(moderator) if moderator else "Desconhecido"


def _add_channel_info_fields(
    embed: discord.Embed,
    channel: discord.abc.GuildChannel,
    *,
    include_category: bool = True,
    channel_label: str | None = None,
) -> None:
    label = channel_label or f"{channel.mention} ({channel.id})"
    embed.add_field(name="Canal:", value=label, inline=False)
    embed.add_field(name="Tipo:", value=channel_type_label(channel), inline=False)
    if include_category and channel.category:
        embed.add_field(name="Categoria:", value=channel.category.name, inline=False)


@bot.listen("on_guild_channel_create")
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    mark_channel_created(channel.id)
    guild_config = await get_guild_config(channel.guild.id)
    channel_logs = await _get_log_target(channel, guild_config)
    if channel_logs is None:
        return
    audit_cache = _get_channel_audit_cache_seconds(guild_config)
    moderator = await find_channel_moderator(
        channel.guild, channel.id, discord.AuditLogAction.channel_create, audit_cache
    )
    moderator_text = _moderator_text(moderator)
    embed = _build_channel_embed("Canal criado", discord.Color.green())
    _add_channel_info_fields(embed, channel, channel_label=f"#{channel.name} ({channel.id})")
    embed.add_field(name="Moderador:", value=moderator_text, inline=False)
    await channel_logs.send(embed=embed)


@bot.listen("on_guild_channel_delete")
async def on_guild_channel_delete(channel: discord.abc.GuildChannel):
    guild_config = await get_guild_config(channel.guild.id)
    channel_logs = await _get_channel_logs(channel.guild, guild_config)
    if channel_logs is None:
        return
    audit_cache = _get_channel_audit_cache_seconds(guild_config)
    moderator = await find_channel_moderator(
        channel.guild, channel.id, discord.AuditLogAction.channel_delete, audit_cache
    )
    moderator_text = _moderator_text(moderator)
    embed = _build_channel_embed("Canal deletado", discord.Color.red())
    _add_channel_info_fields(embed, channel)
    embed.add_field(name="Moderador:", value=moderator_text, inline=False)
    await channel_logs.send(embed=embed)


@bot.listen("on_guild_channel_update")
async def on_guild_channel_update(before: discord.abc.GuildChannel, after: discord.abc.GuildChannel):
    guild_config = await get_guild_config(after.guild.id)
    changes = channel_changes(before, after)
    if not changes:
        return
    member_topic_id = int(getattr(guild_config, "member_topic_channel_id", 0) or 0)
    if member_topic_id and after.id == member_topic_id and all(change.startswith("topico:") for change in changes):
        return
    channel_logs = await _get_channel_logs(after.guild, guild_config)
    if channel_logs is None:
        return
    audit_cache = _get_channel_audit_cache_seconds(guild_config)
    moderator = await find_channel_moderator(
        after.guild, after.id, discord.AuditLogAction.channel_update, audit_cache
    )
    if changes == ["permissoes: alteradas"] and (
        moderator is None or is_recent_create(after.id, window_seconds=120)
    ):
        return
    moderator_text = _moderator_text(moderator)
    embed = _build_channel_embed("Canal atualizado", discord.Color.orange())
    _add_channel_info_fields(embed, after, include_category=False)
    embed.add_field(name="Alteracoes:", value="\n".join(changes), inline=False)
    embed.add_field(name="Moderador:", value=moderator_text, inline=False)
    await channel_logs.send(embed=embed)
