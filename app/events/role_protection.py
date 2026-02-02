import time
from collections import defaultdict
from datetime import timedelta

import discord

from app.bot_instance import bot
from app.discord_helpers import LOGS_BANS, LOGS_CANAIS, LOGS_CARGOS, LOGS_KICKS, ensure_log_channel
from db.repositories import get_guild_config
from utils.audit import can_view_audit_log
from utils.permissions import is_admin

_MASS_ACTION_HITS: dict[tuple[str, int, int], list[float]] = defaultdict(list)


def _counter_key(protection_key: str, guild_id: int, user_id: int) -> tuple[str, int, int]:
    return (protection_key, guild_id, user_id)


def _cleanup_hits(key: tuple[str, int, int], window_seconds: int) -> int:
    now = time.monotonic()
    hits = [ts for ts in _MASS_ACTION_HITS.get(key, []) if now - ts <= window_seconds]
    if hits:
        _MASS_ACTION_HITS[key] = hits
    else:
        _MASS_ACTION_HITS.pop(key, None)
    return len(hits)


def _register_hit(protection_key: str, guild_id: int, user_id: int, window_seconds: int) -> int:
    key = _counter_key(protection_key, guild_id, user_id)
    _cleanup_hits(key, window_seconds)
    _MASS_ACTION_HITS.setdefault(key, []).append(time.monotonic())
    return _cleanup_hits(key, window_seconds)


async def _find_audit_actor(
    guild: discord.Guild,
    action: discord.AuditLogAction,
    target_id: int,
) -> discord.Member | None:
    if not can_view_audit_log(guild):
        return None
    now = discord.utils.utcnow()
    try:
        async for entry in guild.audit_logs(limit=8, action=action):
            if not entry.target or int(getattr(entry.target, "id", 0) or 0) != int(target_id):
                continue
            if (now - entry.created_at).total_seconds() > 30:
                continue
            if not entry.user:
                return None
            actor_id = int(entry.user.id)
            member = guild.get_member(actor_id)
            if member is not None:
                return member
            try:
                return await guild.fetch_member(actor_id)
            except (discord.Forbidden, discord.HTTPException, discord.NotFound):
                return None
    except (discord.Forbidden, discord.HTTPException, discord.NotFound):
        return None
    return None


async def _resolve_guard_log_channel(
    guild: discord.Guild,
    guild_config,
    *,
    config_channel_attr: str,
    fallback_log_name: str,
):
    configured_id = int(getattr(guild_config, config_channel_attr, 0) or 0)
    if configured_id:
        channel = guild.get_channel(configured_id)
        if isinstance(channel, discord.TextChannel):
            return channel
    return await ensure_log_channel(guild, fallback_log_name, guild_config=guild_config)


def _action_label(action: str) -> str:
    mapping = {
        "remove_roles": "Remover todos os cargos",
        "timeout": "Timeout",
        "kick": "Expulsar",
        "ban": "Banir",
        "none": "Apenas registrar",
    }
    return mapping.get(action, action)


def _actor_text(actor: discord.Member | None) -> str:
    if actor is None:
        return "Desconhecido"
    return f"{actor.mention} ({actor.id})"


async def _log_guard_event(
    guild: discord.Guild,
    guild_config,
    *,
    title: str,
    actor: discord.Member | None,
    target_label: str,
    target_value: str,
    count: int,
    limit: int,
    action: str,
    punished: bool,
    details: str | None,
    config_channel_attr: str,
    fallback_log_name: str,
) -> None:
    channel = await _resolve_guard_log_channel(
        guild,
        guild_config,
        config_channel_attr=config_channel_attr,
        fallback_log_name=fallback_log_name,
    )
    if channel is None:
        return
    embed = discord.Embed(
        title=title,
        color=discord.Color.orange() if not punished else discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name=target_label, value=target_value, inline=False)
    embed.add_field(name="Responsável:", value=_actor_text(actor), inline=False)
    embed.add_field(name="Ações na janela:", value=f"{count}/{limit}", inline=True)
    embed.add_field(name="Punição configurada:", value=_action_label(action), inline=True)
    embed.add_field(name="Punição aplicada:", value="Sim" if punished else "Não", inline=True)
    if details:
        embed.add_field(name="Detalhes:", value=details, inline=False)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        return


async def _apply_punishment(
    guild: discord.Guild,
    actor: discord.Member,
    action: str,
    *,
    reason: str,
) -> tuple[bool, str | None]:
    bot_member = guild.me or (bot.user and guild.get_member(bot.user.id))
    if bot_member is None:
        return False, "Bot indisponível para aplicar punição."
    if guild.owner_id == actor.id:
        return False, "Dono do servidor não pode ser punido automaticamente."
    if actor.id == bot_member.id:
        return False, "Ação feita pelo próprio bot."
    if actor.top_role >= bot_member.top_role:
        return False, "Hierarquia impede a punição."

    if action == "none":
        return False, "Apenas registrar configurado."

    try:
        if action == "remove_roles":
            removable = [
                role
                for role in actor.roles
                if not role.is_default() and not role.managed and role < bot_member.top_role
            ]
            if not removable:
                return False, "Nenhum cargo removível encontrado."
            await actor.remove_roles(*removable, reason=reason)
            return True, f"{len(removable)} cargos removidos."
        if action == "timeout":
            await actor.timeout(discord.utils.utcnow() + timedelta(minutes=10), reason=reason)
            return True, "Timeout de 10 minutos aplicado."
        if action == "kick":
            await actor.kick(reason=reason)
            return True, "Usuário expulso."
        if action == "ban":
            await guild.ban(actor, reason=reason, delete_message_days=0)
            return True, "Usuário banido."
    except (discord.Forbidden, discord.HTTPException) as exc:
        return False, f"Falha ao aplicar punição: {exc}"
    return False, "Ação de punição inválida."


async def _handle_mass_guard(
    guild: discord.Guild,
    guild_config,
    *,
    protection_key: str,
    enabled_attr: str,
    limit_attr: str,
    window_attr: str,
    action_attr: str,
    log_channel_attr: str,
    fallback_log_name: str,
    action_title: str,
    target_label: str,
    target_value: str,
    actor: discord.Member | None,
    reason: str,
    log_when_unknown_actor: bool = True,
) -> None:
    if not bool(getattr(guild_config, enabled_attr, False)):
        return
    action = str(getattr(guild_config, action_attr, "remove_roles") or "remove_roles")
    limit = max(1, int(getattr(guild_config, limit_attr, 3) or 3))
    window_minutes = max(1, int(getattr(guild_config, window_attr, 1) or 1))

    if actor is None:
        if log_when_unknown_actor:
            await _log_guard_event(
                guild,
                guild_config,
                title=f"{action_title}: ação detectada",
                actor=None,
                target_label=target_label,
                target_value=target_value,
                count=0,
                limit=limit,
                action=action,
                punished=False,
                details="Não foi possível identificar o responsável no audit log.",
                config_channel_attr=log_channel_attr,
                fallback_log_name=fallback_log_name,
            )
        return

    if bot.user and actor.id == bot.user.id:
        return
    if is_admin(actor, guild_config):
        return

    count = _register_hit(protection_key, guild.id, actor.id, window_minutes * 60)
    if count < limit:
        await _log_guard_event(
            guild,
            guild_config,
            title=f"{action_title}: ação detectada",
            actor=actor,
            target_label=target_label,
            target_value=target_value,
            count=count,
            limit=limit,
            action=action,
            punished=False,
            details=None,
            config_channel_attr=log_channel_attr,
            fallback_log_name=fallback_log_name,
        )
        return

    punished, details = await _apply_punishment(guild, actor, action, reason=reason)
    _MASS_ACTION_HITS.pop(_counter_key(protection_key, guild.id, actor.id), None)
    await _log_guard_event(
        guild,
        guild_config,
        title=f"{action_title}: limite atingido",
        actor=actor,
        target_label=target_label,
        target_value=target_value,
        count=count,
        limit=limit,
        action=action,
        punished=punished,
        details=details,
        config_channel_attr=log_channel_attr,
        fallback_log_name=fallback_log_name,
    )


@bot.listen("on_guild_role_delete")
async def on_guild_role_delete(role: discord.Role):
    guild = role.guild
    guild_config = await get_guild_config(guild.id)
    actor = await _find_audit_actor(guild, discord.AuditLogAction.role_delete, role.id)
    await _handle_mass_guard(
        guild,
        guild_config,
        protection_key="role_delete",
        enabled_attr="anti_role_delete_enabled",
        limit_attr="anti_role_delete_limit",
        window_attr="anti_role_delete_window_minutes",
        action_attr="anti_role_delete_action",
        log_channel_attr="anti_role_delete_log_channel_id",
        fallback_log_name=LOGS_CARGOS,
        action_title="Proteção de cargos",
        target_label="Cargo excluído:",
        target_value=f"{role.name} ({role.id})",
        actor=actor,
        reason="Proteção anti-exclusão em massa de cargos",
        log_when_unknown_actor=True,
    )


@bot.listen("on_member_remove")
async def on_member_remove_mass_guard(member: discord.Member):
    guild = member.guild
    guild_config = await get_guild_config(guild.id)
    if not bool(getattr(guild_config, "anti_kick_enabled", False)):
        return
    actor = await _find_audit_actor(guild, discord.AuditLogAction.kick, member.id)
    await _handle_mass_guard(
        guild,
        guild_config,
        protection_key="kick",
        enabled_attr="anti_kick_enabled",
        limit_attr="anti_kick_limit",
        window_attr="anti_kick_window_minutes",
        action_attr="anti_kick_action",
        log_channel_attr="anti_kick_log_channel_id",
        fallback_log_name=LOGS_KICKS,
        action_title="Proteção de kick",
        target_label="Membro removido:",
        target_value=f"{member} ({member.id})",
        actor=actor,
        reason="Proteção anti-kick em massa",
        log_when_unknown_actor=False,
    )


@bot.listen("on_member_ban")
async def on_member_ban_mass_guard(guild: discord.Guild, user: discord.User):
    guild_config = await get_guild_config(guild.id)
    if not bool(getattr(guild_config, "anti_ban_enabled", False)):
        return
    actor = await _find_audit_actor(guild, discord.AuditLogAction.ban, user.id)
    await _handle_mass_guard(
        guild,
        guild_config,
        protection_key="ban",
        enabled_attr="anti_ban_enabled",
        limit_attr="anti_ban_limit",
        window_attr="anti_ban_window_minutes",
        action_attr="anti_ban_action",
        log_channel_attr="anti_ban_log_channel_id",
        fallback_log_name=LOGS_BANS,
        action_title="Proteção de ban",
        target_label="Usuário banido:",
        target_value=f"{user} ({user.id})",
        actor=actor,
        reason="Proteção anti-ban em massa",
        log_when_unknown_actor=False,
    )


@bot.listen("on_guild_channel_delete")
async def on_guild_channel_delete_mass_guard(channel: discord.abc.GuildChannel):
    guild = channel.guild
    guild_config = await get_guild_config(guild.id)
    if not bool(getattr(guild_config, "anti_channel_delete_enabled", False)):
        return
    actor = await _find_audit_actor(guild, discord.AuditLogAction.channel_delete, channel.id)
    await _handle_mass_guard(
        guild,
        guild_config,
        protection_key="channel_delete",
        enabled_attr="anti_channel_delete_enabled",
        limit_attr="anti_channel_delete_limit",
        window_attr="anti_channel_delete_window_minutes",
        action_attr="anti_channel_delete_action",
        log_channel_attr="anti_channel_delete_log_channel_id",
        fallback_log_name=LOGS_CANAIS,
        action_title="Proteção de canais",
        target_label="Canal excluído:",
        target_value=f"#{channel.name} ({channel.id})",
        actor=actor,
        reason="Proteção anti-exclusão em massa de canais",
        log_when_unknown_actor=True,
    )
