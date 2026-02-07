import discord

from app.discord_helpers import LOGS_VIP, ensure_log_channel
from db import repositories
from db.repositories import get_guild_config
from utils.text import truncate_text


def _vip_role_ids(guild_config) -> set[int]:
    raw = getattr(guild_config, "vip_role_ids", []) or []
    return {int(role_id) for role_id in raw if int(role_id)}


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


async def revoke_vip_benefits(
    guild: discord.Guild,
    user_id: int,
    reason: str,
    guild_config=None,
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

    await _log_vip_revoke(guild, uid, reason, actions, errors, cfg)
    return {
        "ok": not errors,
        "guild_id": int(guild.id),
        "user_id": uid,
        "actions": actions,
        "errors": errors,
    }
