import time
import asyncio

import discord
from discord.ext import commands

from app import db
from app.bot_instance import bot
from app.commands.moderation_helpers import MUTED_ROLE_FALLBACK, build_embed, get_muted_role_id
from app.discord_helpers import ensure_punishment_role, log_punishment
from app.events.message_helpers import mark_skip_delete
from app.utils import (
    can_use_mod_commands,
    has_command_role,
    hierarchy_blocked,
    is_admin,
    set_voice_mute,
    user_tag,
)
from db.repositories import get_guild_config
from utils.permissions import module_enabled
from utils.timeparse import parse_duration_to_seconds


async def _send_transient(
    ctx: commands.Context,
    content: str | None = None,
    *,
    embed: discord.Embed | None = None,
    delay_seconds: int = 5,
) -> None:
    try:
        message = await ctx.send(content=content, embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        return
    if delay_seconds <= 0:
        return
    try:
        await asyncio.sleep(delay_seconds)
        await message.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return


async def _ensure_prefix_ready(ctx: commands.Context, guild_config) -> bool:
    if ctx.guild is None:
        await _send_transient(ctx, "Comando disponivel apenas em servidor.")
        return False
    if not module_enabled(guild_config, "moderation"):
        await _send_transient(ctx, "Modulo moderation desativado.")
        return False
    channel_id = int(getattr(guild_config, "command_channel_id", 0) or 0) if guild_config else 0
    if channel_id and not is_admin(ctx.author, guild_config):
        if ctx.channel is None or ctx.channel.id != channel_id:
            await _send_transient(ctx, f"Use este comando no canal <#{channel_id}>.")
            return False
    return True


async def _safe_delete_command_message(ctx: commands.Context) -> None:
    try:
        mark_skip_delete(ctx.message.id)
        await ctx.message.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return


def _resolve_duration_and_reason(
    tempo: str | None, motivo: str
) -> tuple[str | None, str, int | None, bool]:
    reason = motivo.strip()
    duration_seconds = parse_duration_to_seconds(tempo)
    if tempo and duration_seconds is None and not reason:
        reason = tempo.strip()
        tempo = None
        duration_seconds = None
    if tempo and duration_seconds is None:
        return tempo, reason, None, False
    return tempo, reason, duration_seconds, True


@bot.command(name="mutar")
async def t_mutar(
    ctx: commands.Context,
    usuario: discord.Member,
    tempo: str | None = None,
    *,
    motivo: str = "",
):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_prefix_ready(ctx, guild_config):
        return
    if not (
        has_command_role(ctx.author, guild_config, "mutar")
        or can_use_mod_commands(ctx.author, guild_config)
    ):
        await _send_transient(ctx, "Sem permissao para usar este comando.")
        await _safe_delete_command_message(ctx)
        return
    bot_member = ctx.guild.me if ctx.guild else None
    if bot_member and hierarchy_blocked(ctx.author, usuario, bot_member):
        await _send_transient(ctx, "Nao posso mutar este usuario.")
        await _safe_delete_command_message(ctx)
        return
    tempo, reason, duration_seconds, ok = _resolve_duration_and_reason(tempo, motivo)
    if not ok:
        await _send_transient(ctx, "Tempo invalido. Use 10m, 2h, 1d.")
        await _safe_delete_command_message(ctx)
        return
    if not reason:
        await _send_transient(ctx, "Motivo obrigatorio.")
        await _safe_delete_command_message(ctx)
        return

    muted_role_id = get_muted_role_id(guild_config)
    role = await ensure_punishment_role(ctx.guild, MUTED_ROLE_FALLBACK, muted_role_id, "mutado")
    if role not in usuario.roles:
        existing = await db.get_mute(ctx.guild.id, usuario.id)
        if existing and existing.get("role") == "mutado":
            await _send_transient(ctx, "Este usuario ja esta mutado.")
            await _safe_delete_command_message(ctx)
            return

        await usuario.add_roles(role, reason=reason)
        if usuario.voice and usuario.voice.channel:
            await set_voice_mute(usuario, True)

        expires_at = time.time() + duration_seconds if duration_seconds else None
        await db.upsert_mute(ctx.guild.id, usuario.id, "mutado", expires_at, reason)

        tempo_text = tempo if duration_seconds else "Permanente"
        embed = build_embed(
            "Usuario mutado",
            discord.Color.orange(),
            [
                ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
                ("Motivo", reason),
                ("Tempo", tempo_text),
            ],
        )
        await _send_transient(ctx, embed=embed)
        await log_punishment(
            ctx.guild,
            "Mute aplicado",
            discord.Color.orange(),
            f"{usuario.mention} mutado por {ctx.author.mention}\nMotivo: {reason}",
            guild_config=guild_config,
        )
        await _safe_delete_command_message(ctx)
        return

    await _send_transient(ctx, "Este usuario ja esta mutado.")
    await _safe_delete_command_message(ctx)
