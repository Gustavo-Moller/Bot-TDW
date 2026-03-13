import asyncio
from datetime import datetime, timezone
import discord

import config
from db import repositories
from app.bot_instance import bot
from app.discord_helpers import (
    LOGS_BOOST,
    LOGS_CARGOS,
    LOGS_VIP,
    LOGS_ENTRADA,
    LOGS_BANS,
    LOGS_BOT_ADD,
    LOGS_KICKS,
    LOGS_SAIDA,
    ensure_log_channel,
    find_role_moderator,
)
from app.events.member_topic import update_member_topic
from app.events.member_helpers import (
    record_invite_create,
    record_invite_delete,
    resolve_inviter_details,
)
from app.vip import revoke_vip_benefits
from app.utils import account_age_days, format_roles, get_inviter_text, get_welcome_channel, user_tag
from db.repositories import get_guild_config
from utils.audit import can_view_audit_log
from utils.permissions import module_enabled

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
    notifications_role_id = int(getattr(guild_config, "notifications_role_id", 0) or 0)
    if not notifications_role_id:
        notifications_role_id = int(getattr(config, "NOTIFICATIONS_ROLE_ID", 0) or 0)
    if notifications_role_id:
        role_ids.add(notifications_role_id)
    return {rid for rid in role_ids if rid}


def _member_has_vip_role(member: discord.Member, guild_config) -> bool:
    vip_ids = {int(role_id) for role_id in (getattr(guild_config, "vip_role_ids", []) or []) if int(role_id)}
    if not vip_ids:
        return False
    return any(role.id in vip_ids for role in member.roles)


def _admin_role_ids(guild_config) -> set[int]:
    raw = getattr(guild_config, "admin_role_ids", []) or []
    return {int(role_id) for role_id in raw if int(role_id)}


def _vip_revoke_reason_on_role_update(before: discord.Member, after: discord.Member, guild_config) -> str:
    admin_ids = _admin_role_ids(guild_config)
    if admin_ids:
        added_role_ids = {int(role.id) for role in after.roles if role not in before.roles}
        if added_role_ids.intersection(admin_ids):
            return "Usuario virou administrador"
    return "VIP removido/expirado"


async def _vip_role_id_set(guild_id: int, guild_config) -> set[int]:
    vip_ids = {int(role_id) for role_id in (getattr(guild_config, "vip_role_ids", []) or []) if int(role_id)}
    try:
        custom_ids = await repositories.list_vip_custom_role_ids(guild_id)
    except Exception:
        custom_ids = []
    vip_ids.update(int(role_id) for role_id in custom_ids if int(role_id))
    return vip_ids


def _split_vip_roles(roles: list[discord.Role], vip_ids: set[int]) -> tuple[list[discord.Role], list[discord.Role]]:
    vip_roles: list[discord.Role] = []
    common_roles: list[discord.Role] = []
    for role in roles:
        if role.id in vip_ids:
            vip_roles.append(role)
        else:
            common_roles.append(role)
    return vip_roles, common_roles


def _current_member_vip_role_id(member: discord.Member, vip_ids: set[int]) -> int | None:
    for role in sorted(member.roles, key=lambda r: r.position, reverse=True):
        if role.id in vip_ids:
            return int(role.id)
    return None


async def _maybe_revoke_vip_benefits(before: discord.Member, after: discord.Member, guild_config) -> str | None:
    if before.bot or after.bot:
        return None
    if _member_has_vip_role(before, guild_config) and not _member_has_vip_role(after, guild_config):
        reason = _vip_revoke_reason_on_role_update(before, after, guild_config)
        await revoke_vip_benefits(
            after.guild,
            after.id,
            reason=reason,
            guild_config=guild_config,
            emit_log=False,
        )
        return reason
    return None


def _welcome_message(member: discord.Member, guild_config) -> str:
    default_text = str(getattr(config, "DEFAULT_WELCOME_MESSAGE_TEXT", "Bem Vindo(a) a TDW") or "")
    default_prefix = str(getattr(config, "DEFAULT_WELCOME_MESSAGE_PREFIX", "") or "")
    prefix = str(getattr(guild_config, "welcome_message_prefix", default_prefix) or "").strip()
    base_text = str(getattr(guild_config, "welcome_message_text", default_text) or "").strip()
    if base_text:
        base_text = base_text.replace("{server}", member.guild.name).replace("{guild}", member.guild.name)
    if prefix:
        return f"{prefix} {base_text} {member.mention}"
    return f"{base_text} {member.mention}"


def _build_member_counter_embed(
    title: str, color: discord.Color, member: discord.Member, inviter: discord.User | str | None
) -> discord.Embed:
    created_str = member.created_at.strftime("%d/%m/%Y")
    created_days = account_age_days(member)
    inviter_text = _moderator_text(inviter)
    embed = discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=f"{member.mention} ({user_tag(member)})", inline=False)
    embed.add_field(name="Criado h :", value=f"{created_days} dias ({created_str})", inline=False)
    embed.add_field(name="Convidado por:", value=inviter_text, inline=False)
    return embed


def _build_role_change_embed(
    title: str,
    color: discord.Color,
    member: discord.Member,
    roles: list[discord.Role],
    role_label: str,
    moderator_text: str,
) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=f"{member.mention} ({user_tag(member)})", inline=False)
    embed.add_field(name=role_label, value=format_roles(roles), inline=False)
    embed.add_field(name="Moderador:", value=moderator_text, inline=False)
    return embed


def _format_counter_footer(counter: dict) -> str:
    return f"FAKES {counter['fakes']} | SAIDAS {counter['total_leaves']} | TOTAL {counter['total_joins']}"


async def _send_member_counter_log(
    guild: discord.Guild,
    guild_config,
    log_id: str,
    title: str,
    color: discord.Color,
    member: discord.Member,
    inviter: discord.User | str | None,
    counter: dict,
) -> None:
    channel_logs = await ensure_log_channel(guild, log_id, guild_config=guild_config)
    if not channel_logs:
        return
    embed = _build_member_counter_embed(title, color, member, inviter)
    embed.set_footer(text=_format_counter_footer(counter))
    await channel_logs.send(embed=embed)


async def _send_boost_log(
    guild: discord.Guild,
    guild_config,
    title: str,
    color: discord.Color,
    description: str,
) -> None:
    channel_boost = await ensure_log_channel(guild, LOGS_BOOST, guild_config=guild_config)
    if not channel_boost:
        return
    embed = discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
        description=description,
    )
    await channel_boost.send(embed=embed)


def _moderator_text(moderator: discord.User | None) -> str:
    if isinstance(moderator, str):
        return moderator
    return get_inviter_text(moderator) if moderator else "Desconhecido"


def _build_mod_action_embed(
    title: str,
    color: discord.Color,
    user: discord.abc.User,
    moderator: discord.User | None,
    reason: str | None = None,
    source: str | None = None,
) -> discord.Embed:
    embed = discord.Embed(title=title, color=color, timestamp=discord.utils.utcnow())
    embed.add_field(name="Usuario:", value=f"{user.mention} ({user.id})", inline=False)
    embed.add_field(name="Moderador:", value=_moderator_text(moderator), inline=False)
    if reason:
        embed.add_field(name="Motivo:", value=reason, inline=False)
    if source:
        embed.add_field(name="Origem:", value=source, inline=False)
    return embed


async def _find_recent_audit_entry(
    guild: discord.Guild,
    action: discord.AuditLogAction,
    target_id: int,
    max_age_seconds: int = 12,
):
    if not can_view_audit_log(guild):
        return None
    now = discord.utils.utcnow()
    try:
        async for entry in guild.audit_logs(limit=5, action=action):
            if entry.target and entry.target.id == target_id:
                age = (now - entry.created_at).total_seconds()
                if age <= max_age_seconds:
                    return entry
    except discord.Forbidden:
        return None
    return None



def _is_admin(user: discord.Member | discord.User, guild_config) -> bool:
    if not isinstance(user, (discord.Member, discord.User)):
        return False
        
    # Check ID whitelist
    admin_user_ids = {int(uid) for uid in (getattr(guild_config, "admin_user_ids", []) or []) if int(uid)}
    if user.id in admin_user_ids:
        return True
        
    # Check Permissions/Roles (only if Member)
    if isinstance(user, discord.Member):
        if user.guild_permissions.administrator:
            return True
        admin_role_ids = _admin_role_ids(guild_config)
        if any(role.id in admin_role_ids for role in user.roles):
            return True
            
    return False


@bot.event
async def on_member_join(member: discord.Member):
    guild_config = await get_guild_config(member.guild.id)
    
    # ========================================================================
    # Blacklist Check
    # ========================================================================
    blacklist_entry = repositories.check_blacklist(member.guild.id, member.id)
    if blacklist_entry:
        reason = blacklist_entry.get("reason", "Sem motivo")
        try:
            await member.ban(reason=f"Blacklist: {reason}")
        except (discord.Forbidden, discord.HTTPException):
            pass
            
        if module_enabled(guild_config, "logs"):
             channel_bans = await ensure_log_channel(member.guild, LOGS_BANS, guild_config=guild_config)
             if channel_bans:
                 embed = _build_mod_action_embed(
                     "Banimento automÃ¡tico (Blacklist)",
                     discord.Color.dark_red(),
                     member,
                     None,
                     reason,
                     "blacklist"
                 )
                 await channel_bans.send(embed=embed)
        return
    
    # ========================================================================
    # Anti-Bot Check
    # ========================================================================
    if member.bot and getattr(guild_config, "anti_bot_enabled", False):
        authorized = False
        # Check who added the bot
        entry = await _find_recent_audit_entry(member.guild, discord.AuditLogAction.bot_add, member.id, max_age_seconds=60)
        
        executor = None
        if entry and entry.user:
            executor = member.guild.get_member(entry.user.id) or entry.user
            if _is_admin(executor, guild_config):
                authorized = True
        
        if not authorized:
            reason = "Anti-Bot: Bot não autorizado (adicionado por desconhecido ou não-admin)"
            try:
                await member.kick(reason=reason)
            except (discord.Forbidden, discord.HTTPException):
                pass
            
            if module_enabled(guild_config, "logs"):
                channel_logs = await ensure_log_channel(
                    member.guild, LOGS_ENTRADA, guild_config=guild_config
                )
                if channel_logs:
                    embed = _build_mod_action_embed(
                        "Bot Bloqueado",
                        discord.Color.red(),
                        member,
                        executor or (entry.user if entry else None),
                        reason,
                        "anti-bot"
                    )
                    await channel_logs.send(embed=embed)
            return

    # Check Account Age
    created_days = account_age_days(member)
    min_age_enabled = bool(getattr(guild_config, "min_account_age_enabled", False))
    min_age_days = int(getattr(guild_config, "min_account_age_days", 0) or 0)
    if min_age_enabled and min_age_days > 0 and created_days < min_age_days:
        reason = f"Conta muito nova ({created_days}d < {min_age_days}d)"
        try:
            await member.kick(reason=reason)
        except (discord.Forbidden, discord.HTTPException):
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

    inviter_user: discord.User | None = None
    inviter_display: discord.User | str | None = None
    if module_enabled(guild_config, "logs") and member.guild.me:
        invites_cooldown = int(getattr(guild_config, "invites_fetch_cooldown_seconds", 0) or 0)
        inviter_user, invite_source_label = await resolve_inviter_details(member, invites_cooldown)
        inviter_display = invite_source_label or inviter_user

    joins = 1
    fakes = 1 if created_days < 7 else 0
    await repositories.increment_counters(member.guild.id, member.id, joins=joins, fakes=fakes)
    counter = await repositories.get_counter_values(member.guild.id, member.id)

    await _send_member_counter_log(
        member.guild,
        guild_config,
        LOGS_ENTRADA,
        "Entrou no servidor",
        discord.Color.green(),
        member,
        inviter_display,
        counter,
    )
    if member.bot:
        channel_bot = await ensure_log_channel(member.guild, LOGS_BOT_ADD, guild_config=guild_config)
        if channel_bot:
            embed = _build_mod_action_embed(
                "Bot adicionado",
                discord.Color.blue(),
                member,
                inviter_user,
            )
            await channel_bot.send(embed=embed)


@bot.event
async def on_member_remove(member: discord.Member):
    guild_config = await get_guild_config(member.guild.id)
    audit_entry = await _find_recent_audit_entry(
        member.guild,
        discord.AuditLogAction.kick,
        member.id,
    )
    if audit_entry and member.guild.me and audit_entry.user and audit_entry.user.id != member.guild.me.id:
        channel_kick = await ensure_log_channel(member.guild, LOGS_KICKS, guild_config=guild_config)
        if channel_kick:
            reason = audit_entry.reason or "Sem motivo"
            embed = _build_mod_action_embed(
                "Kick aplicado",
                discord.Color.orange(),
                member,
                audit_entry.user,
                reason,
                "manual",
            )
            await channel_kick.send(embed=embed)
        return
    if audit_entry and member.guild.me and audit_entry.user and audit_entry.user.id == member.guild.me.id:
        return
    await update_member_topic(member.guild, guild_config=guild_config)
    await repositories.increment_counters(member.guild.id, member.id, leaves=1)
    counter = await repositories.get_counter_values(member.guild.id, member.id)

    await _send_member_counter_log(
        member.guild,
        guild_config,
        LOGS_SAIDA,
        "Saiu do servidor",
        discord.Color.red(),
        member,
        None,
        counter,
    )


@bot.event
async def on_member_ban(guild: discord.Guild, user: discord.User):
    guild_config = await get_guild_config(guild.id)
    entry = await _find_recent_audit_entry(guild, discord.AuditLogAction.ban, user.id)
    if entry is None:
        return
    if guild.me and entry.user and entry.user.id == guild.me.id:
        return
    channel_bans = await ensure_log_channel(guild, LOGS_BANS, guild_config=guild_config)
    if channel_bans:
        reason = entry.reason or "Sem motivo"
        embed = _build_mod_action_embed(
            "Ban aplicado",
            discord.Color.red(),
            user,
            entry.user,
            reason,
            "manual",
        )
        await channel_bans.send(embed=embed)


@bot.event
async def on_member_unban(guild: discord.Guild, user: discord.User):
    guild_config = await get_guild_config(guild.id)
    entry = await _find_recent_audit_entry(guild, discord.AuditLogAction.unban, user.id)
    if entry is None:
        return
    if guild.me and entry.user and entry.user.id == guild.me.id:
        return
    channel_bans = await ensure_log_channel(guild, LOGS_BANS, guild_config=guild_config)
    if channel_bans:
        reason = entry.reason or "Sem motivo"
        embed = _build_mod_action_embed(
            "Unban aplicado",
            discord.Color.green(),
            user,
            entry.user,
            reason,
            "manual",
        )
        await channel_bans.send(embed=embed)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    if before.roles == after.roles:
        return
    guild_config = await get_guild_config(after.guild.id)
    vip_revoke_reason = await _maybe_revoke_vip_benefits(before, after, guild_config)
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
    vip_ids = await _vip_role_id_set(after.guild.id, guild_config)
    vip_added, common_added = _split_vip_roles(added, vip_ids)
    vip_removed, common_removed = _split_vip_roles(removed, vip_ids)
    vip_record = None
    if vip_added or vip_removed:
        current_vip_role_id = _current_member_vip_role_id(after, vip_ids)
        if current_vip_role_id:
            await repositories.upsert_vip_member(
                after.guild.id,
                after.id,
                current_vip_role_id,
                source="automatico",
            )
            vip_record = await repositories.get_vip_member(after.guild.id, after.id)
        else:
            await repositories.deactivate_vip_member(
                after.guild.id,
                after.id,
                source="automatico",
            )

    moderator = None
    if can_view_audit_log(after.guild):
        audit_cache = int(getattr(guild_config, "audit_log_cache_seconds", 0) or 0)
        moderator = await find_role_moderator(after.guild, after.id, cache_ttl_seconds=audit_cache)
    moderator_text = _moderator_text(moderator)

    channel_roles = None
    if common_added or common_removed:
        channel_roles = await ensure_log_channel(after.guild, LOGS_CARGOS, guild_config=guild_config)
    channel_vip = None
    if vip_added or vip_removed:
        channel_vip = await ensure_log_channel(after.guild, LOGS_VIP, guild_config=guild_config)

    if common_added and channel_roles:
        embed = _build_role_change_embed(
            "Cargo adicionado",
            discord.Color.green(),
            after,
            common_added,
            "Cargos adicionados:",
            moderator_text,
        )
        await channel_roles.send(embed=embed)

    if common_removed and channel_roles:
        embed = _build_role_change_embed(
            "Cargo removido",
            discord.Color.red(),
            after,
            common_removed,
            "Cargos removidos:",
            moderator_text,
        )
        await channel_roles.send(embed=embed)

    if vip_added and channel_vip:
        embed = _build_role_change_embed(
            "VIP adicionado",
            discord.Color.green(),
            after,
            vip_added,
            "Cargos VIP adicionados:",
            moderator_text,
        )
        if vip_record and vip_record.get("expires_at"):
            try:
                expira_text = discord.utils.format_dt(
                    datetime.fromtimestamp(float(vip_record["expires_at"]), tz=timezone.utc),
                    style="f",
                )
            except (TypeError, ValueError, OSError):
                expira_text = "-"
            embed.add_field(name="Expira em", value=expira_text, inline=False)
        await channel_vip.send(embed=embed)

    if vip_removed and channel_vip:
        embed = _build_role_change_embed(
            "VIP removido",
            discord.Color.red(),
            after,
            vip_removed,
            "Cargos VIP removidos:",
            moderator_text,
        )
        if vip_revoke_reason:
            embed.add_field(name="Motivo", value=vip_revoke_reason, inline=False)
        await channel_vip.send(embed=embed)

    if before.premium_since is None and after.premium_since is not None:
        await _send_boost_log(
            after.guild,
            guild_config,
            "Boost no servidor",
            discord.Color.magenta(),
            f"{after.mention} acabou de impulsionar o servidor!",
        )
    elif before.premium_since is not None and after.premium_since is None:
        await _send_boost_log(
            after.guild,
            guild_config,
            "Boost removido",
            discord.Color.red(),
            f"{after.mention} removeu o boost do servidor.",
        )


@bot.event
async def on_invite_create(invite: discord.Invite):
    record_invite_create(invite)


@bot.event
async def on_invite_delete(invite: discord.Invite):
    record_invite_delete(invite)
