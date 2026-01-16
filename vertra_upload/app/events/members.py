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

invites_cache = {}
_invites_last_fetch = {}

EXCLUDED_ROLE_IDS = {
    rid
    for rid in (
        config.MUTADO_ROLE_ID,
        config.CASTIGO_ROLE_ID,
        1428512295775895622,
        1460778864308392030,
    )
    if rid
}


def _can_view_audit_log(guild: discord.Guild) -> bool:
    me = guild.me or guild.get_member(bot.user.id) if bot.user else None
    return bool(me and me.guild_permissions.view_audit_log)


def _can_fetch_invites(guild_id: int) -> bool:
    cooldown = max(0, int(config.INVITES_FETCH_COOLDOWN_SECONDS))
    if cooldown == 0:
        return True
    now = time.time()
    last = _invites_last_fetch.get(guild_id, 0.0)
    return now - last >= cooldown


def _mark_invites_fetch(guild_id: int) -> None:
    _invites_last_fetch[guild_id] = time.time()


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
    await update_member_topic(member.guild)
    channel = get_welcome_channel(member.guild)
    if channel:
        try:
            msg = await channel.send(f"<:tdw:1424419272922366123> Bem vindo(a) TDW {member.mention}")
            await asyncio.sleep(25)
            await msg.delete()
        except discord.Forbidden:
            pass

    inviter = None
    if (
        member.guild.me
        and member.guild.me.guild_permissions.manage_guild
        and _can_fetch_invites(member.guild.id)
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
    db.increment_counters(member.guild.id, member.id, joins=joins, fakes=fakes)
    counter = db.get_counter_values(member.guild.id, member.id)

    channel_logs = await ensure_log_channel(member.guild, LOGS_ENTRADA)
    if channel_logs:
        created_str = member.created_at.strftime("%d/%m/%Y")
        created_days = account_age_days(member)
        embed = discord.Embed(
            title="Entrou no servidor",
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Membro:", value=f"{member.mention} ({member_tag(member)})", inline=False)
        embed.add_field(name="Criado h :", value=f"{created_days} dias ({created_str})", inline=False)
        embed.add_field(name="Convidado por:", value=inviter_text(inviter), inline=False)
        embed.set_footer(
            text=(f"FAKES {counter['fakes']} | SAIDAS {counter['total_leaves']} | TOTAL {counter['total_joins']}")
        )
        await channel_logs.send(embed=embed)


@bot.event
async def on_member_remove(member: discord.Member):
    await update_member_topic(member.guild)
    db.increment_counters(member.guild.id, member.id, leaves=1)
    counter = db.get_counter_values(member.guild.id, member.id)

    channel_logs = await ensure_log_channel(member.guild, LOGS_SAIDA)
    if channel_logs:
        created_str = member.created_at.strftime("%d/%m/%Y")
        created_days = account_age_days(member)
        embed = discord.Embed(
            title="Saiu do servidor",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Membro:", value=f"{member.mention} ({member_tag(member)})", inline=False)
        embed.add_field(name="Criado h :", value=f"{created_days} dias ({created_str})", inline=False)
        embed.add_field(name="Convidado por:", value="Desconhecido", inline=False)
        embed.set_footer(
            text=(f"FAKES {counter['fakes']} | SAIDAS {counter['total_leaves']} | TOTAL {counter['total_joins']}")
        )
        await channel_logs.send(embed=embed)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    if before.roles == after.roles:
        return
    added = [
        role
        for role in after.roles
        if role not in before.roles and not role.is_default() and role.id not in EXCLUDED_ROLE_IDS
    ]
    removed = [
        role
        for role in before.roles
        if role not in after.roles and not role.is_default() and role.id not in EXCLUDED_ROLE_IDS
    ]
    if not added and not removed:
        return

    channel_logs = await ensure_log_channel(after.guild, LOGS_CARGOS)
    if channel_logs is None:
        return

    moderator = None
    if _can_view_audit_log(after.guild):
        moderator = await find_role_moderator(after.guild, after.id)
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
        channel_boost = await ensure_log_channel(after.guild, LOGS_BOOST)
        if channel_boost:
            embed = discord.Embed(
                title="Boost no servidor",
                color=discord.Color.magenta(),
                timestamp=discord.utils.utcnow(),
                description=f"{after.mention} acabou de impulsionar o servidor!",
            )
            await channel_boost.send(embed=embed)
    elif before.premium_since is not None and after.premium_since is None:
        channel_boost = await ensure_log_channel(after.guild, LOGS_BOOST)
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
