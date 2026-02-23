import discord

from app.discord_helpers import LOGS_VIP, LOGS_VIP_RENEWAL, ensure_log_channel
from db import repositories
from db.repositories import get_guild_config
from utils.text import truncate_text


def _vip_role_ids(guild_config) -> set[int]:
    raw = getattr(guild_config, "vip_role_ids", []) or []
    return {int(role_id) for role_id in raw if int(role_id)}


def _vip_settings(guild_config, role_id: int) -> dict:
    settings = getattr(guild_config, "vip_settings", {}) or {}
    if not isinstance(settings, dict):
        return {}
    return settings.get(str(int(role_id)), {}) if role_id else {}


def _vip_allows_call(guild_config, role_id: int) -> bool:
    cfg = _vip_settings(guild_config, role_id)
    return int(cfg.get("call_category_id", 0) or 0) > 0


def _vip_shawty_limit(guild_config, role_id: int) -> int:
    cfg = _vip_settings(guild_config, role_id)
    if not bool(cfg.get("allow_shawty")):
        return 0
    return max(0, int(cfg.get("shawty_limit", 0) or 0))


def _result_text(values: list[str], fallback: str) -> str:
    if not values:
        return fallback
    return truncate_text("\n".join(values), 1024)


async def _log_vip_revoke(
    guild: discord.Guild,
    user_id: int,
    reason: str,
    actions: list[str],
    errors: list[str],
    guild_config,
) -> None:
    channel = await ensure_log_channel(guild, LOGS_VIP, guild_config=guild_config)
    if not channel:
        return
    embed = discord.Embed(
        title="VIP revogado",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=f"<@{int(user_id)}> ({int(user_id)})", inline=False)
    embed.add_field(name="Motivo", value=truncate_text(str(reason or "Sem motivo"), 1024), inline=False)
    embed.add_field(name="Acoes", value=_result_text(actions, "Nenhuma"), inline=False)
    embed.add_field(name="Erros", value=_result_text(errors, "Nenhum"), inline=False)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        pass


async def _log_vip_reconcile(
    guild: discord.Guild,
    user_id: int,
    old_role_id: int,
    new_role_id: int,
    actions: list[str],
    errors: list[str],
    guild_config,
) -> None:
    channel_id = int(getattr(guild_config, "vip_renewal_log_channel_id", 0) or 0)
    channel = guild.get_channel(channel_id) if channel_id > 0 else None
    if channel is None and channel_id > 0:
        try:
            fetched = await guild.fetch_channel(channel_id)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            fetched = None
        channel = fetched
    if channel is None:
        channel = await ensure_log_channel(guild, LOGS_VIP_RENEWAL, guild_config=guild_config)
    if not channel:
        return
    embed = discord.Embed(
        title="VIP alterado",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=f"<@{int(user_id)}> ({int(user_id)})", inline=False)
    embed.add_field(name="VIP antigo", value=f"<@&{int(old_role_id)}>" if old_role_id else "-", inline=True)
    embed.add_field(name="VIP novo", value=f"<@&{int(new_role_id)}>" if new_role_id else "-", inline=True)
    embed.add_field(name="Acoes", value=_result_text(actions, "Nenhuma"), inline=False)
    embed.add_field(name="Erros", value=_result_text(errors, "Nenhum"), inline=False)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        pass


async def revoke_vip_benefits(
    guild: discord.Guild,
    user_id: int,
    reason: str,
    guild_config=None,
    emit_log: bool = True,
) -> dict[str, object]:
    uid = int(user_id)
    cfg = guild_config or await get_guild_config(guild.id)
    actions: list[str] = []
    errors: list[str] = []

    member = guild.get_member(uid)
    vip_ids = _vip_role_ids(cfg)
    if member and vip_ids:
        vip_roles = [role for role in member.roles if role.id in vip_ids]
        if vip_roles:
            try:
                await member.remove_roles(*vip_roles, reason=f"VIP revogado: {reason}")
                actions.append(f"cargo_vip_removido={len(vip_roles)}")
            except (discord.Forbidden, discord.HTTPException) as exc:
                errors.append(f"falha_remover_cargo_vip: {exc}")

    call_id = await repositories.get_vip_call(guild.id, uid)
    if call_id:
        channel = guild.get_channel(int(call_id))
        if channel and hasattr(channel, "delete"):
            try:
                await channel.delete(reason=f"Call VIP removida: {reason}")
                actions.append(f"call_vip_removida={int(call_id)}")
            except (discord.Forbidden, discord.HTTPException) as exc:
                errors.append(f"falha_remover_call_vip: {exc}")
        else:
            actions.append("call_vip_ausente")
    await repositories.clear_vip_call(guild.id, uid)

    role_id = await repositories.get_vip_custom_role(guild.id, uid)
    if role_id:
        role = guild.get_role(int(role_id))
        if role:
            try:
                await role.delete(reason=f"Cargo VIP removido: {reason}")
                actions.append(f"cargo_vip_custom_removido={int(role_id)}")
            except discord.NotFound:
                actions.append("cargo_vip_custom_ja_removido")
            except (discord.Forbidden, discord.HTTPException) as exc:
                errors.append(f"falha_remover_cargo_vip_custom: {exc}")
        else:
            actions.append("cargo_vip_custom_ausente")
    await repositories.clear_vip_custom_role(guild.id, uid)

    shawty_targets = await repositories.list_shawty_targets(guild.id, uid)
    shawty_role_id = int(getattr(cfg, "shawty_role_id", 0) or 0)
    shawty_role = guild.get_role(shawty_role_id) if shawty_role_id else None
    for target_id in shawty_targets:
        target = guild.get_member(int(target_id))
        if target and shawty_role and shawty_role in target.roles:
            try:
                await target.remove_roles(shawty_role, reason=f"Shawty removido: {reason}")
                actions.append(f"shawty_removido={int(target_id)}")
            except (discord.Forbidden, discord.HTTPException) as exc:
                errors.append(f"falha_remover_shawty_{int(target_id)}: {exc}")
        await repositories.remove_shawty_target(guild.id, uid, int(target_id))
    await repositories.clear_shawty_targets(guild.id, uid)
    await repositories.deactivate_vip_member(guild.id, uid, source=str(reason or "automatico"))

    if emit_log:
        await _log_vip_revoke(guild, uid, reason, actions, errors, cfg)
    return {
        "ok": not errors,
        "guild_id": int(guild.id),
        "user_id": uid,
        "actions": actions,
        "errors": errors,
    }


async def reconcile_vip_benefits(
    guild: discord.Guild,
    user_id: int,
    old_role_id: int,
    new_role_id: int,
    guild_config=None,
) -> dict[str, object]:
    uid = int(user_id)
    old_id = int(old_role_id or 0)
    new_id = int(new_role_id or 0)
    cfg = guild_config or await get_guild_config(guild.id)
    actions: list[str] = []
    errors: list[str] = []

    member = guild.get_member(uid)
    if member is not None:
        role_add = guild.get_role(new_id) if new_id else None
        if role_add and role_add not in member.roles:
            try:
                await member.add_roles(role_add, reason="Troca de VIP")
                actions.append(f"cargo_vip_adicionado={new_id}")
            except (discord.Forbidden, discord.HTTPException) as exc:
                errors.append(f"falha_adicionar_cargo_vip: {exc}")

        remove_ids = _vip_role_ids(cfg).difference({new_id})
        roles_remove = [role for role in member.roles if role.id in remove_ids]
        if roles_remove:
            try:
                await member.remove_roles(*roles_remove, reason="Troca de VIP")
                actions.append(f"cargos_vip_antigos_removidos={len(roles_remove)}")
            except (discord.Forbidden, discord.HTTPException) as exc:
                errors.append(f"falha_remover_cargos_vip_antigos: {exc}")

    old_call_allowed = _vip_allows_call(cfg, old_id)
    new_call_allowed = _vip_allows_call(cfg, new_id)
    call_id = await repositories.get_vip_call(guild.id, uid)
    if call_id and old_call_allowed and not new_call_allowed:
        channel = guild.get_channel(int(call_id))
        if channel and hasattr(channel, "delete"):
            try:
                await channel.delete(reason="Novo VIP sem permissao para call")
                actions.append(f"call_vip_removida={int(call_id)}")
            except (discord.Forbidden, discord.HTTPException) as exc:
                errors.append(f"falha_remover_call_vip: {exc}")
        await repositories.clear_vip_call(guild.id, uid)
    elif call_id:
        actions.append("call_vip_mantida")

    new_limit = _vip_shawty_limit(cfg, new_id)
    target_ids = await repositories.list_shawty_targets(guild.id, uid)
    shawty_role_id = int(getattr(cfg, "shawty_role_id", 0) or 0)
    shawty_role = guild.get_role(shawty_role_id) if shawty_role_id else None
    if new_limit <= 0:
        for target_id in target_ids:
            target = guild.get_member(int(target_id))
            if target and shawty_role and shawty_role in target.roles:
                try:
                    await target.remove_roles(shawty_role, reason="Novo VIP sem permissao de Shawty")
                    actions.append(f"shawty_removido={int(target_id)}")
                except (discord.Forbidden, discord.HTTPException) as exc:
                    errors.append(f"falha_remover_shawty_{int(target_id)}: {exc}")
            await repositories.remove_shawty_target(guild.id, uid, int(target_id))
        if target_ids:
            actions.append("shawty_limpo")
    elif len(target_ids) > new_limit:
        to_remove = sorted(int(tid) for tid in target_ids)[new_limit:]
        for target_id in to_remove:
            target = guild.get_member(int(target_id))
            if target and shawty_role and shawty_role in target.roles:
                try:
                    await target.remove_roles(shawty_role, reason="Limite de Shawty reduzido")
                    actions.append(f"shawty_ajustado={int(target_id)}")
                except (discord.Forbidden, discord.HTTPException) as exc:
                    errors.append(f"falha_ajustar_shawty_{int(target_id)}: {exc}")
            await repositories.remove_shawty_target(guild.id, uid, int(target_id))
        actions.append(f"shawty_limite_reduzido={new_limit}")
    elif target_ids:
        actions.append("shawty_mantido")

    await _log_vip_reconcile(guild, uid, old_id, new_id, actions, errors, cfg)
    return {
        "ok": not errors,
        "guild_id": int(guild.id),
        "user_id": uid,
        "old_role_id": old_id,
        "new_role_id": new_id,
        "actions": actions,
        "errors": errors,
    }
