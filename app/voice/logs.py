import asyncio
import time

import discord

from app.bot_instance import bot
from app.discord_helpers import (
    LOGS_VOZ,
    ensure_log_channel,
    find_recent_voice_actor,
    find_voice_moderator,
    inviter_text,
    member_tag,
)
from db.repositories import get_guild_config
_voice_log_recent = {}


def _can_view_audit_log(guild: discord.Guild) -> bool:
    me = guild.me or guild.get_member(bot.user.id) if bot.user else None
    return bool(me and me.guild_permissions.view_audit_log)


def _voice_context(before: discord.VoiceState, after: discord.VoiceState):
    before_channel = before.channel
    after_channel = after.channel
    before_name = before_channel.mention if before_channel else "Nenhum"
    after_name = after_channel.mention if after_channel else "Nenhum"
    before_cat = before_channel.category.name if before_channel and before_channel.category else "Sem categoria"
    after_cat = after_channel.category.name if after_channel and after_channel.category else "Sem categoria"
    before_id = before_channel.id if before_channel else 0
    after_id = after_channel.id if after_channel else 0
    return before_name, after_name, before_cat, after_cat, before_id, after_id


def _voice_action_config(before: discord.VoiceState, after: discord.VoiceState):
    if before.channel and not after.channel:
        return "Saiu do canal", "Voice: saiu do canal", discord.Color.red(), discord.AuditLogAction.member_disconnect
    if not before.channel and after.channel:
        return "Entrou no canal", "Voice: entrou no canal", discord.Color.green(), None
    if before.channel and after.channel and before.channel.id != after.channel.id:
        return "Mudou de canal", "Voice: mudou de canal", discord.Color.orange(), discord.AuditLogAction.member_move
    return None, None, None, None


async def _maybe_voice_moderator(
    member: discord.Member,
    audit_action: discord.AuditLogAction | None,
    channel_id: int,
    guild_config,
):
    if not audit_action or not _can_view_audit_log(member.guild):
        return None
    delay_seconds = int(getattr(guild_config, "voice_audit_delay_seconds", 0) or 0)
    await asyncio.sleep(max(0, delay_seconds))
    max_age_seconds = int(getattr(guild_config, "voice_audit_max_age_seconds", 0) or 0)
    strict = bool(getattr(guild_config, "voice_audit_strict", False))
    allow_multi = bool(getattr(guild_config, "voice_audit_allow_multi_disconnect", True))
    cache_ttl = int(getattr(guild_config, "audit_log_cache_seconds", 0) or 0)
    moderator = await find_voice_moderator(
        member.guild,
        member.id,
        audit_action,
        max_age_seconds=max_age_seconds,
        expected_channel_id=channel_id,
        strict=strict,
        cache_ttl_seconds=cache_ttl,
    )
    if moderator or strict:
        return moderator
    return await find_recent_voice_actor(
        member.guild,
        audit_action,
        max_age_seconds=max_age_seconds,
        expected_channel_id=channel_id,
        allow_multi=allow_multi if audit_action == discord.AuditLogAction.member_disconnect else False,
    )


def _should_log_voice_event(guild_id: int, member_id: int, action: str, before_id: int, after_id: int) -> bool:
    dedupe_key = (guild_id, member_id, action, before_id, after_id)
    now = time.time()
    last_time = _voice_log_recent.get(dedupe_key, 0.0)
    if now - last_time < 3:
        return False
    _voice_log_recent[dedupe_key] = now
    return True


def _voice_embed(
    action: str,
    title: str,
    color: discord.Color,
    member: discord.Member,
    moderator: discord.User | None,
    before_name: str,
    after_name: str,
    before_cat: str,
    after_cat: str,
):
    embed = discord.Embed(title=title, color=color, timestamp=discord.utils.utcnow())
    if moderator:
        if action == "Movido de canal":
            embed.description = f"{inviter_text(moderator)} moveu um membro de canal."
        elif action == "Desconectado do canal":
            embed.description = f"{inviter_text(moderator)} desconectou um membro do canal."
        else:
            embed.description = f"{action} - **{member.display_name}**"
    else:
        embed.description = f"{action} - **{member.display_name}**"
    if not moderator:
        embed.add_field(name="Membro", value=f"{member.mention} ({member_tag(member)})", inline=False)
    embed.add_field(name="Antes", value=f"{before_name}\nCategoria: {before_cat}", inline=True)
    embed.add_field(name="Depois", value=f"{after_name}\nCategoria: {after_cat}", inline=True)
    if moderator:
        embed.add_field(name="Moderador", value=inviter_text(moderator), inline=False)
    return embed


async def log_voice_update(
    member: discord.Member, before: discord.VoiceState, after: discord.VoiceState, guild_config=None
):
    if guild_config is None:
        guild_config = await get_guild_config(member.guild.id)
    channel = await ensure_log_channel(member.guild, LOGS_VOZ, guild_config=guild_config)
    if channel is None:
        return
    before_name, after_name, before_cat, after_cat, before_id, after_id = _voice_context(before, after)
    action, title, color, audit_action = _voice_action_config(before, after)
    if not action:
        return

    channel_id = after_id if after_id else before_id
    moderator = await _maybe_voice_moderator(member, audit_action, channel_id, guild_config)
    if moderator:
        if audit_action == discord.AuditLogAction.member_disconnect:
            disconnect_action = "Desconectado do canal"
            disconnect_title = "Voice: desconectado do canal"
            disconnect_color = discord.Color.red()
            if _should_log_voice_event(member.guild.id, member.id, disconnect_action, before_id, after_id):
                embed = _voice_embed(
                    disconnect_action,
                    disconnect_title,
                    disconnect_color,
                    member,
                    moderator,
                    before_name,
                    after_name,
                    before_cat,
                    after_cat,
                )
                await channel.send(embed=embed)

            leave_action = "Saiu do canal"
            leave_title = "Voice: saiu do canal"
            leave_color = discord.Color.red()
            if _should_log_voice_event(member.guild.id, member.id, leave_action, before_id, after_id):
                embed = _voice_embed(
                    leave_action,
                    leave_title,
                    leave_color,
                    member,
                    None,
                    before_name,
                    after_name,
                    before_cat,
                    after_cat,
                )
                await channel.send(embed=embed)
            return
        elif audit_action == discord.AuditLogAction.member_move:
            moved_action = "Movido de canal"
            moved_title = "Voice: movido de canal"
            moved_color = discord.Color.orange()
            if _should_log_voice_event(member.guild.id, member.id, moved_action, before_id, after_id):
                embed = _voice_embed(
                    moved_action,
                    moved_title,
                    moved_color,
                    member,
                    moderator,
                    before_name,
                    after_name,
                    before_cat,
                    after_cat,
                )
                await channel.send(embed=embed)

            change_action = "Mudou de canal"
            change_title = "Voice: mudou de canal"
            change_color = discord.Color.orange()
            if _should_log_voice_event(member.guild.id, member.id, change_action, before_id, after_id):
                embed = _voice_embed(
                    change_action,
                    change_title,
                    change_color,
                    member,
                    None,
                    before_name,
                    after_name,
                    before_cat,
                    after_cat,
                )
                await channel.send(embed=embed)
            return

    if not _should_log_voice_event(member.guild.id, member.id, action, before_id, after_id):
        return

    embed = _voice_embed(
        action,
        title,
        color,
        member,
        moderator,
        before_name,
        after_name,
        before_cat,
        after_cat,
    )
    await channel.send(embed=embed)
