import asyncio
import time

import discord

import config
from app import db
from app.bot_instance import bot
from app.discord_helpers import (
    LOGS_BOOST,
    LOGS_CARGOS,
    LOGS_ENTRADA,
    LOGS_SAIDA,
    ensure_log_channel,
    find_role_moderator,
    inviter_text,
    member_tag,
)
from app.events.member_topic import update_member_topic
from app.utils import account_age_days, format_roles, get_welcome_channel
from db.repositories import get_guild_config
from utils.permissions import module_enabled

invites_cache = {}
_invites_last_fetch = {}

def _excluded_role_ids(guild_config) -> set[int]:
    castigo_role_id = int(getattr(guild_config, "castigo_role_id", 0) or 0)
    default_castigo = int(getattr(config, "DEFAULT_CASTIGO_ROLE_ID", 0) or 0)
    role_ids = {castigo_role_id or default_castigo}
    muted_role_id = int(getattr(guild_config, "muted_role_id", 0) or 0)
    if muted_role_id:
        role_ids.add(muted_role_id)
    else:
        default_muted = int(getattr(config, "DEFAULT_MUTED_ROLE_ID", 0) or 0)
        if default_muted:
            role_ids.add(default_muted)
    return {rid for rid in role_ids if rid}


def _welcome_message(member: discord.Member, guild_config) -> str:
    default_text = str(getattr(config, "DEFAULT_WELCOME_MESSAGE_TEXT", "Bem Vindo(a) a TDW") or "")
    default_prefix = str(getattr(config, "DEFAULT_WELCOME_MESSAGE_PREFIX", "") or "")
    prefix = str(getattr(guild_config, "welcome_message_prefix", default_prefix) or "").strip()
    base_text = str(getattr(guild_config, "welcome_message_text", default_text) or "").strip()
    if prefix:
        return f"{prefix} {base_text} {member.mention}"
    return f"{base_text} {member.mention}"


def _build_member_counter_embed(
    title: str, color: discord.Color, member: discord.Member, inviter: discord.User | None
) -> discord.Embed:
    created_str = member.created_at.strftime("%d/%m/%Y")
    created_days = account_age_days(member)
    embed = discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=f"{member.mention} ({member_tag(member)})", inline=False)
    embed.add_field(name="Criado h :", value=f"{created_days} dias ({created_str})", inline=False)
    embed.add_field(name="Convidado por:", value=inviter_text(inviter), inline=False)
    return embed


def _can_view_audit_log(guild: discord.Guild) -> bool:
    me = guild.me or guild.get_member(bot.user.id) if bot.user else None
    return bool(me and me.guild_permissions.view_audit_log)


def _can_fetch_invites(guild_id: int, cooldown_seconds: int) -> bool:
    cooldown = max(0, int(cooldown_seconds))
    if cooldown == 0:
        return True
    now = time.monotonic()
    last = _invites_last_fetch.get(guild_id, 0.0)
    return now - last >= cooldown


def _mark_invites_fetch(guild_id: int) -> None:
    _invites_last_fetch[guild_id] = time.monotonic()


async def warm_invites_cache(guilds: list[discord.Guild]):
    for guild in guilds:
        if guild.me and guild.me.guild_permissions.manage_guild:
            try:
                invites = await guild.invites()
                invites_cache[guild.id] = {invite.code: invite.uses for invite in invites}
            except discord.Forbidden:
                invites_cache[guild.id] = {}
            _mark_invites_fetch(guild.id)
        else:
            invites_cache[guild.id] = {}


@bot.event
async def on_member_join(member: discord.Member):
    guild_config = await get_guild_config(member.guild.id)
    min_age_enabled = bool(getattr(guild_config, "min_account_age_enabled", False))
    min_age_days = int(getattr(guild_config, "min_account_age_days", 0) or 0)
    if min_age_enabled and min_age_days > 0:
        created_days = account_age_days(member)
        if created_days < min_age_days:
            reason = f"Conta muito nova ({created_days}d < {min_age_days}d)"
            try:
                await member.kick(reason=reason)
            except discord.Forbidden:
                pass
            except discord.HTTPException:
                pass
            if module_enabled(guild_config, "logs"):
                channel_logs = await ensure_log_channel(
                    member.guild, LOGS_ENTRADA, guild_config=guild_config
                )
                if channel_logs:
                    embed = _build_member_counter_embed(
                        "Entrada bloqueada",
                        discord.Color.red(),
                        member,
                        None,
                    )
                    embed.add_field(name="Motivo", value=reason, inline=False)
                    await channel_logs.send(embed=embed)
            return
    await update_member_topic(member.guild, guild_config=guild_config)
    if module_enabled(guild_config, "welcome"):
        channel = get_welcome_channel(member.guild, guild_config)
        if channel:
            try:
                msg = await channel.send(_welcome_message(member, guild_config))
                delete_after = max(0, int(getattr(guild_config, "welcome_delete_seconds", 15) or 0))
                if delete_after:
                    await asyncio.sleep(delete_after)
                    await msg.delete()
            except discord.Forbidden:
                pass

    inviter = None
    if module_enabled(guild_config, "logs") and member.guild.me:
        invites_cooldown = int(getattr(guild_config, "invites_fetch_cooldown_seconds", 0) or 0)
        if member.guild.me.guild_permissions.manage_guild and _can_fetch_invites(
            member.guild.id, invites_cooldown
        ):
            try:
                invites = await member.guild.invites()
                cached = invites_cache.get(member.guild.id, {})
                new_cache = {}
                for invite in invites:
                    new_cache[invite.code] = invite.uses
                    if invite.code in cached and invite.uses > cached[invite.code]:
                        inviter = invite.inviter
                invites_cache[member.guild.id] = new_cache
            except discord.Forbidden:
                inviter = None
                invites_cache[member.guild.id] = {}
            _mark_invites_fetch(member.guild.id)

    joins = 1
    fakes = 1 if account_age_days(member) < 7 else 0
    await db.increment_counters(member.guild.id, member.id, joins=joins, fakes=fakes)
    counter = await db.get_counter_values(member.guild.id, member.id)

    channel_logs = await ensure_log_channel(member.guild, LOGS_ENTRADA, guild_config=guild_config)
    if channel_logs:
        embed = _build_member_counter_embed("Entrou no servidor", discord.Color.green(), member, inviter)
        embed.set_footer(
            text=(f"FAKES {counter['fakes']} | SAIDAS {counter['total_leaves']} | TOTAL {counter['total_joins']}")
        )
        await channel_logs.send(embed=embed)


@bot.event
async def on_member_remove(member: discord.Member):
    guild_config = await get_guild_config(member.guild.id)
    await update_member_topic(member.guild, guild_config=guild_config)
    await db.increment_counters(member.guild.id, member.id, leaves=1)
    counter = await db.get_counter_values(member.guild.id, member.id)

    channel_logs = await ensure_log_channel(member.guild, LOGS_SAIDA, guild_config=guild_config)
    if channel_logs:
        embed = _build_member_counter_embed("Saiu do servidor", discord.Color.red(), member, None)
        embed.set_footer(
            text=(f"FAKES {counter['fakes']} | SAIDAS {counter['total_leaves']} | TOTAL {counter['total_joins']}")
        )
        await channel_logs.send(embed=embed)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    if before.roles == after.roles:
        return
    guild_config = await get_guild_config(after.guild.id)
    if not module_enabled(guild_config, "logs"):
        return
    excluded_role_ids = _excluded_role_ids(guild_config)
    added = [
        role
        for role in after.roles
        if role not in before.roles and not role.is_default() and role.id not in excluded_role_ids
    ]
    removed = [
        role
        for role in before.roles
        if role not in after.roles and not role.is_default() and role.id not in excluded_role_ids
    ]
    if not added and not removed:
        return

    channel_logs = await ensure_log_channel(after.guild, LOGS_CARGOS, guild_config=guild_config)
    if channel_logs is None:
        return

    moderator = None
    if _can_view_audit_log(after.guild):
        audit_cache = int(getattr(guild_config, "audit_log_cache_seconds", 0) or 0)
        moderator = await find_role_moderator(after.guild, after.id, cache_ttl_seconds=audit_cache)
    moderator_text = inviter_text(moderator) if moderator else "Desconhecido"

    if added:
        embed = discord.Embed(
            title="Cargo adicionado",
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Membro:", value=f"{after.mention} ({member_tag(after)})", inline=False)
        embed.add_field(name="Cargos adicionados:", value=format_roles(added), inline=False)
        embed.add_field(name="Moderador:", value=moderator_text, inline=False)
        await channel_logs.send(embed=embed)

    if removed:
        embed = discord.Embed(
            title="Cargo removido",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Membro:", value=f"{after.mention} ({member_tag(after)})", inline=False)
        embed.add_field(name="Cargos removidos:", value=format_roles(removed), inline=False)
        embed.add_field(name="Moderador:", value=moderator_text, inline=False)
        await channel_logs.send(embed=embed)

    if before.premium_since is None and after.premium_since is not None:
        channel_boost = await ensure_log_channel(after.guild, LOGS_BOOST, guild_config=guild_config)
        if channel_boost:
            embed = discord.Embed(
                title="Boost no servidor",
                color=discord.Color.magenta(),
                timestamp=discord.utils.utcnow(),
                description=f"{after.mention} acabou de impulsionar o servidor!",
            )
            await channel_boost.send(embed=embed)
    elif before.premium_since is not None and after.premium_since is None:
        channel_boost = await ensure_log_channel(after.guild, LOGS_BOOST, guild_config=guild_config)
        if channel_boost:
            embed = discord.Embed(
                title="Boost removido",
                color=discord.Color.red(),
                timestamp=discord.utils.utcnow(),
                description=f"{after.mention} removeu o boost do servidor.",
            )
            await channel_boost.send(embed=embed)


@bot.event
async def on_invite_create(invite: discord.Invite):
    cache = invites_cache.get(invite.guild.id, {})
    cache[invite.code] = invite.uses or 0
    invites_cache[invite.guild.id] = cache


@bot.event
async def on_invite_delete(invite: discord.Invite):
    cache = invites_cache.get(invite.guild.id, {})
    cache.pop(invite.code, None)
    invites_cache[invite.guild.id] = cache
