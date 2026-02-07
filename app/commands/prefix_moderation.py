import time
import asyncio

import discord
from discord.ext import commands

from db import repositories
import config
from app.bot_instance import bot
from app.commands.moderation_helpers import (
    CASTIGO_ROLE_FALLBACK,
    MUTED_ROLE_FALLBACK,
    build_embed,
    get_castigo_role_id,
    get_muted_role_id,
    get_clear_settings,
    resolve_role,
)
from app.discord_helpers import (
    LOGS_COMANDOS,
    ensure_log_channel,
    ensure_punishment_role,
    log_ban_action,
    log_kick_action,
    log_punishment,
)
from app.events.message_helpers import mark_skip_delete
from app.utils import (
    can_manage_channels,
    can_manage_messages,
    can_manage_roles,
    can_use_ban_command,
    can_use_kick_command,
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
    delay_seconds: int | None = None,
    guild_config=None,
) -> None:
    try:
        message = await ctx.send(content=content, embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        return
    if delay_seconds is None:
        if guild_config is None and ctx.guild is not None:
            guild_config = await get_guild_config(ctx.guild.id)
        fallback = int(getattr(config, "DEFAULT_COMMAND_DELETE_SECONDS", 0) or 0)
        delay_seconds = int(getattr(guild_config, "command_delete_seconds", fallback) or 0)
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


def _split_cargo_motivo(text: str) -> tuple[str, str]:
    raw = (text or "").strip()
    if "|" in raw:
        cargo, motivo = raw.split("|", 1)
        return cargo.strip(), motivo.strip()
    return raw, ""


PREFIX_USAGE = {
    "mutar": "mutar @usuario 10m motivo",
    "castigo": "castigo @usuario 10m motivo",
    "unmute": "unmute @usuario motivo(opc)",
    "kick": "kick @usuario motivo",
    "ban": "ban @usuario 0-7dias motivo",
    "unban": "unban id_usuario motivo(opc)",
    "addcargo": "addcargo @usuario Cargo com espaco | motivo(opc)",
    "removercargo": "removercargo @usuario Cargo com espaco | motivo(opc)",
    "lock": "lock (canal opc)",
    "unlock": "unlock (canal opc)",
    "limpar": "limpar 10",
    "limparall": "limparall",
    "purge": "purge 50(opc)",
    "nuke": "nuke motivo(opc)",
    "setusername": "setusername novo_nome",
    "setavatar": "setavatar (anexe imagem)",
    "setbanner": "setbanner (anexe imagem)",
    "tempo-call": "tempo-call",
    "top-call": "top-call",
    "reset-call": "reset-call @usuario(opc)",
    "rank": "rank @usuario(opc)",
    "top-xp": "top-xp",
    "reset-xp": "reset-xp @usuario(opc)",
    "perfil": "perfil @usuario(opc)",
    "health": "health (true/false)",
    "help": "help",
}


async def _ensure_clear_ready(ctx: commands.Context, guild_config, command_name: str) -> bool:
    if not await _ensure_prefix_ready(ctx, guild_config):
        return False
    if not (
        has_command_role(ctx.author, guild_config, command_name)
        or can_manage_messages(ctx.author, guild_config)
    ):
        await _send_transient(ctx, "Sem permissao para usar este comando.")
        await _safe_delete_command_message(ctx)
        return False
    return True


async def _ensure_command_access(
    ctx: commands.Context,
    guild_config,
    command_name: str,
    permission_check,
    *,
    target: discord.Member | None = None,
) -> bool:
    if not await _ensure_prefix_ready(ctx, guild_config):
        return False
    has_access = has_command_role(ctx.author, guild_config, command_name)
    if not has_access and command_name == "unlock":
        has_access = has_command_role(ctx.author, guild_config, "unlok")
    if not (
        has_access
        or permission_check(ctx.author, guild_config)
    ):
        await _send_transient(ctx, "Sem permissao para usar este comando.")
        await _safe_delete_command_message(ctx)
        return False
    bot_member = ctx.guild.me if ctx.guild else None
    if target and bot_member and hierarchy_blocked(ctx.author, target, bot_member):
        await _send_transient(ctx, "Nao posso executar este comando neste usuario.")
        await _safe_delete_command_message(ctx)
        return False
    return True


async def _ensure_role_access_prefix(
    ctx: commands.Context, guild_config, target: discord.Member, role: discord.Role, command_name: str
) -> bool:
    if not await _ensure_prefix_ready(ctx, guild_config):
        return False
    if not (
        has_command_role(ctx.author, guild_config, command_name)
        or can_manage_roles(ctx.author, guild_config)
    ):
        await _send_transient(ctx, "Sem permissao para usar este comando.")
        await _safe_delete_command_message(ctx)
        return False
    bot_member = ctx.guild.me if ctx.guild else None
    if not bot_member or not bot_member.guild_permissions.manage_roles:
        await _send_transient(ctx, "Bot sem permissao para gerenciar cargos.")
        await _safe_delete_command_message(ctx)
        return False
    if ctx.guild and ctx.guild.owner_id != ctx.author.id and target.id == ctx.guild.owner_id:
        await _send_transient(ctx, "Nao posso alterar cargos do dono do servidor.")
        await _safe_delete_command_message(ctx)
        return False
    if hierarchy_blocked(ctx.author, target, bot_member):
        await _send_transient(ctx, "Nao posso alterar cargos deste usuario.")
        await _safe_delete_command_message(ctx)
        return False
    if role.is_default():
        await _send_transient(ctx, "Cargo invalido.")
        await _safe_delete_command_message(ctx)
        return False
    if role.managed:
        await _send_transient(ctx, "Nao posso alterar cargos gerenciados.")
        await _safe_delete_command_message(ctx)
        return False
    if role >= bot_member.top_role:
        await _send_transient(ctx, "Meu cargo precisa estar acima desse cargo.")
        await _safe_delete_command_message(ctx)
        return False
    if ctx.guild and ctx.guild.owner_id != ctx.author.id and role >= ctx.author.top_role:
        await _send_transient(ctx, "Seu cargo precisa estar acima desse cargo.")
        await _safe_delete_command_message(ctx)
        return False
    return True


async def _safe_delete_command_message(ctx: commands.Context) -> None:
    try:
        mark_skip_delete(ctx.message.id)
        await ctx.message.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return


def _prefix_command_status(error: commands.CommandError | None) -> str:
    if error is None:
        return "OK"
    if isinstance(error, commands.CommandInvokeError) and error.original is not None:
        error = error.original
    if isinstance(error, commands.MissingRequiredArgument):
        return "Erro: argumento obrigatorio ausente"
    if isinstance(error, commands.BadArgument):
        return "Erro: argumento invalido"
    return f"Erro: {type(error).__name__}"


async def _log_prefix_command(
    ctx: commands.Context, error: commands.CommandError | None = None
) -> None:
    if ctx.guild is None or ctx.command is None:
        return
    guild_config = await get_guild_config(ctx.guild.id)
    channel = await ensure_log_channel(ctx.guild, LOGS_COMANDOS, guild_config=guild_config)
    if channel is None:
        return
    command_text = (
        str(ctx.message.content or "").strip()
        if ctx.message is not None
        else f"{ctx.prefix}{ctx.command.qualified_name}"
    )
    embed = discord.Embed(
        title="<:cmd:1414310312546406531> Comando utilizado",
        color=discord.Color.blue() if error is None else discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=ctx.author.mention, inline=False)
    embed.add_field(name="Canal:", value=ctx.channel.mention if ctx.channel else "DM", inline=False)
    embed.add_field(name="Comando:", value=command_text or "desconhecido", inline=False)
    embed.add_field(name="Status:", value=_prefix_command_status(error), inline=False)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        return


def _resolve_duration_and_reason(
    tempo: str | None, motivo: str, default_minutes: int
) -> tuple[str | None, str, int | None, bool]:
    reason = motivo.strip()
    duration_seconds = parse_duration_to_seconds(tempo)
    if tempo and duration_seconds is None and not reason:
        reason = tempo.strip()
        tempo = None
        duration_seconds = None
    if tempo and duration_seconds is None:
        return tempo, reason, None, False
    if (tempo is None or not str(tempo).strip()) and duration_seconds is None and default_minutes > 0:
        duration_seconds = default_minutes * 60
        tempo = f"{default_minutes}m"
    return tempo, reason, duration_seconds, True


def _get_default_timeout_minutes(guild_config) -> int:
    fallback = int(getattr(config, "DEFAULT_DEFAULT_TIMEOUT_MINUTES", 0) or 0)
    value = int(getattr(guild_config, "default_timeout_minutes", fallback) or 0)
    return max(0, value)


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
    default_minutes = _get_default_timeout_minutes(guild_config)
    tempo, reason, duration_seconds, ok = _resolve_duration_and_reason(
        tempo, motivo, default_minutes
    )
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
    if role is None:
        await _send_transient(ctx, "Cargo de mute nao configurado.")
        await _safe_delete_command_message(ctx)
        return
    if role not in usuario.roles:
        existing = await repositories.get_mute(ctx.guild.id, usuario.id)
        if existing and existing.get("role") == "mutado":
            await _send_transient(ctx, "Este usuario ja esta mutado.")
            await _safe_delete_command_message(ctx)
            return

        await usuario.add_roles(role, reason=reason)
        if usuario.voice and usuario.voice.channel:
            await set_voice_mute(usuario, True)

        expires_at = time.time() + duration_seconds if duration_seconds else None
        await repositories.upsert_mute(ctx.guild.id, usuario.id, "mutado", expires_at, reason)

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
            source="comando",
        )
        await _safe_delete_command_message(ctx)
        return

    await _send_transient(ctx, "Este usuario ja esta mutado.")
    await _safe_delete_command_message(ctx)


@bot.command(name="limpar")
async def t_limpar(ctx: commands.Context, quantidade: int):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_clear_ready(ctx, guild_config, "limpar"):
        return
    if ctx.channel is None:
        await _send_transient(ctx, "Comando disponivel apenas em canais de texto.")
        return
    if quantidade < 1 or quantidade > 200:
        await _send_transient(ctx, "Quantidade invalida. Use 1-200.")
        await _safe_delete_command_message(ctx)
        return
    limit, batch_size, delay_seconds = get_clear_settings(guild_config)
    if limit and quantidade > limit:
        await _send_transient(ctx, f"Limite maximo por operacao: {limit} mensagens.")
        await _safe_delete_command_message(ctx)
        return
    await _safe_delete_command_message(ctx)
    remaining = quantidade
    total_deleted = 0
    try:
        while remaining > 0:
            batch = min(remaining, batch_size)
            try:
                deleted = await ctx.channel.purge(limit=batch)
            except discord.NotFound:
                deleted = []
            total_deleted += len(deleted)
            remaining -= batch
            if remaining > 0:
                await asyncio.sleep(delay_seconds)
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para apagar mensagens neste canal.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao apagar mensagens.")
        return
    await _send_transient(ctx, f"Apagadas {total_deleted} mensagens.")


@bot.command(name="limparall")
async def t_limparall(ctx: commands.Context):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_clear_ready(ctx, guild_config, "limparall"):
        return
    if ctx.channel is None:
        await _send_transient(ctx, "Comando disponivel apenas em canais de texto.")
        return
    _, batch_size, delay_seconds = get_clear_settings(guild_config)
    delay_seconds = max(1, int(delay_seconds))
    await _safe_delete_command_message(ctx)
    total_deleted = 0
    try:
        while True:
            try:
                deleted = await ctx.channel.purge(limit=batch_size)
            except discord.NotFound:
                deleted = []
            if not deleted:
                break
            total_deleted += len(deleted)
            if len(deleted) < batch_size:
                break
            await asyncio.sleep(delay_seconds)
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para apagar mensagens neste canal.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao apagar mensagens.")
        return
    await _send_transient(ctx, f"Apagadas {total_deleted} mensagens.")


@bot.command(name="castigo")
async def t_castigo(
    ctx: commands.Context,
    usuario: discord.Member,
    tempo: str | None = None,
    *,
    motivo: str = "",
):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "castigo", can_use_mod_commands, target=usuario):
        return
    default_minutes = _get_default_timeout_minutes(guild_config)
    tempo, reason, duration_seconds, ok = _resolve_duration_and_reason(
        tempo, motivo, default_minutes
    )
    if not ok:
        await _send_transient(ctx, "Tempo invalido. Use 10m, 2h, 1d.")
        await _safe_delete_command_message(ctx)
        return
    if not reason:
        await _send_transient(ctx, "Motivo obrigatorio.")
        await _safe_delete_command_message(ctx)
        return
    castigo_role_id = get_castigo_role_id(guild_config)
    role = await ensure_punishment_role(ctx.guild, CASTIGO_ROLE_FALLBACK, castigo_role_id, "castigo")
    if role is None:
        await _send_transient(ctx, "Cargo de castigo nao configurado.")
        await _safe_delete_command_message(ctx)
        return
    if role in usuario.roles:
        await _send_transient(ctx, "Este usuario ja esta em castigo.")
        await _safe_delete_command_message(ctx)
        return
    existing = await repositories.get_mute(ctx.guild.id, usuario.id)
    if existing and existing.get("role") == "castigo":
        await _send_transient(ctx, "Este usuario ja esta em castigo.")
        await _safe_delete_command_message(ctx)
        return
    await usuario.add_roles(role, reason=reason)
    if usuario.voice and usuario.voice.channel:
        await set_voice_mute(usuario, True)
    expires_at = time.time() + duration_seconds if duration_seconds else None
    await repositories.upsert_mute(ctx.guild.id, usuario.id, "castigo", expires_at, reason)
    tempo_text = tempo if duration_seconds else "Permanente"
    embed = build_embed(
        "Usuario em castigo",
        discord.Color.orange(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Motivo", reason),
            ("Tempo", tempo_text),
        ],
    )
    await _send_transient(ctx, embed=embed, delay_seconds=0)
    await log_punishment(
        ctx.guild,
        "Castigo aplicado",
        discord.Color.orange(),
        f"{usuario.mention} castigado por {ctx.author.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.command(name="unmute")
async def t_unmute(ctx: commands.Context, usuario: discord.Member, *, motivo: str | None = None):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "unmute", can_use_mod_commands, target=usuario):
        return
    castigo_role_id = get_castigo_role_id(guild_config)
    role_castigo = await ensure_punishment_role(ctx.guild, CASTIGO_ROLE_FALLBACK, castigo_role_id, "castigo")
    muted_role_id = get_muted_role_id(guild_config)
    role_mutado = await ensure_punishment_role(ctx.guild, MUTED_ROLE_FALLBACK, muted_role_id, "mutado")
    if role_castigo is None and role_mutado is None:
        await _send_transient(ctx, "Cargos de punicao nao configurados.")
        await _safe_delete_command_message(ctx)
        return
    removed_roles = []
    reason = (motivo or "Sem motivo").strip()
    if role_castigo and role_castigo in usuario.roles:
        await usuario.remove_roles(role_castigo, reason=reason)
        removed_roles.append("castigo")
    if role_mutado and role_mutado in usuario.roles:
        await usuario.remove_roles(role_mutado, reason=reason)
        removed_roles.append("mutado")
    if usuario.voice and usuario.voice.channel:
        await set_voice_mute(usuario, False)
    if not removed_roles:
        await _send_transient(ctx, "Este usuario nao esta punido.")
        await _safe_delete_command_message(ctx)
        return
    await repositories.delete_mute(ctx.guild.id, usuario.id)
    embed = build_embed(
        "Punicao removida",
        discord.Color.green(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Removido", ", ".join(removed_roles)),
            ("Motivo", reason),
        ],
    )
    await _send_transient(ctx, embed=embed, delay_seconds=0)
    await log_punishment(
        ctx.guild,
        "Punicao removida",
        discord.Color.green(),
        f"{usuario.mention} despunido por {ctx.author.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.command(name="kick")
async def t_kick(ctx: commands.Context, usuario: discord.Member, *, motivo: str = ""):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "kick", can_use_kick_command, target=usuario):
        return
    reason = motivo.strip()
    if not reason:
        await _send_transient(ctx, "Motivo obrigatorio.")
        await _safe_delete_command_message(ctx)
        return
    try:
        await ctx.guild.kick(usuario, reason=reason)
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para expulsar usuarios.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao expulsar usuario. Tente de novo.")
        return
    embed = build_embed(
        "Usuario expulso",
        discord.Color.orange(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Motivo", reason),
        ],
    )
    await _send_transient(ctx, embed=embed, delay_seconds=0)
    await log_kick_action(
        ctx.guild,
        "Kick aplicado",
        discord.Color.orange(),
        f"{usuario.mention} expulso por {ctx.author.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.command(name="ban")
async def t_ban(ctx: commands.Context, usuario: discord.Member, dias: str | None = None, *, motivo: str = ""):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "ban", can_use_ban_command, target=usuario):
        return
    reason = motivo.strip()
    delete_days = 0
    if dias:
        dias = dias.strip()
        if dias.isdigit():
            delete_days = int(dias)
        else:
            reason = f"{dias} {reason}".strip()
    if not reason:
        await _send_transient(ctx, "Motivo obrigatorio.")
        await _safe_delete_command_message(ctx)
        return
    delete_days = min(max(delete_days, 0), 7)
    try:
        await ctx.guild.ban(usuario, reason=reason, delete_message_days=delete_days)
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para banir usuarios.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao banir usuario. Tente de novo.")
        return
    embed = build_embed(
        "Usuario banido",
        discord.Color.red(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Motivo", reason),
        ],
    )
    await _send_transient(ctx, embed=embed, delay_seconds=0)
    await log_ban_action(
        ctx.guild,
        "Ban aplicado",
        discord.Color.red(),
        f"{usuario.mention} banido por {ctx.author.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.command(name="unban")
async def t_unban(ctx: commands.Context, usuario_id: str, *, motivo: str = ""):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "unban", can_use_ban_command):
        return
    raw = usuario_id.strip()
    if raw.startswith("<@") and raw.endswith(">"):
        raw = raw.strip("<@!>")
    if not raw.isdigit():
        await _send_transient(ctx, "Informe um ID valido.")
        await _safe_delete_command_message(ctx)
        return
    reason = motivo.strip() or "Sem motivo"
    try:
        user = await bot.fetch_user(int(raw))
        await ctx.guild.unban(user, reason=reason)
    except discord.NotFound:
        await _send_transient(ctx, "Usuario nao encontrado ou nao banido.")
        return
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para desbanir usuarios.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao desbanir usuario.")
        return
    await _send_transient(ctx, f"Usuario desbanido: <@{raw}>")
    await log_ban_action(
        ctx.guild,
        "Unban aplicado",
        discord.Color.green(),
        f"<@{raw}> desbanido por {ctx.author.mention}\nMotivo: {reason}",
        guild_config=guild_config,
        source="comando",
    )


@bot.command(name="addcargo")
async def t_addcargo(ctx: commands.Context, usuario: discord.Member, *, cargo_e_motivo: str = ""):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    cargo, motivo = _split_cargo_motivo(cargo_e_motivo)
    role = resolve_role(ctx.guild, cargo) if ctx.guild else None
    if role is None:
        await _send_transient(ctx, "Cargo invalido.")
        await _safe_delete_command_message(ctx)
        return
    if not await _ensure_role_access_prefix(ctx, guild_config, usuario, role, "addcargo"):
        return
    if role in usuario.roles:
        await _send_transient(ctx, "Este usuario ja possui este cargo.")
        await _safe_delete_command_message(ctx)
        return
    reason = (motivo or "Sem motivo").strip()
    try:
        await usuario.add_roles(role, reason=reason)
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para adicionar este cargo.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao adicionar o cargo.")
        return
    embed = build_embed(
        "Cargo adicionado",
        discord.Color.green(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Cargo", role.mention),
            ("Motivo", reason),
        ],
    )
    await _send_transient(ctx, embed=embed, delay_seconds=0)


@bot.command(name="removercargo")
async def t_removercargo(ctx: commands.Context, usuario: discord.Member, *, cargo_e_motivo: str = ""):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    cargo, motivo = _split_cargo_motivo(cargo_e_motivo)
    role = resolve_role(ctx.guild, cargo) if ctx.guild else None
    if role is None:
        await _send_transient(ctx, "Cargo invalido.")
        await _safe_delete_command_message(ctx)
        return
    if not await _ensure_role_access_prefix(ctx, guild_config, usuario, role, "removercargo"):
        return
    if role not in usuario.roles:
        await _send_transient(ctx, "Este usuario nao possui este cargo.")
        await _safe_delete_command_message(ctx)
        return
    reason = (motivo or "Sem motivo").strip()
    try:
        await usuario.remove_roles(role, reason=reason)
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para remover este cargo.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao remover o cargo.")
        return
    embed = build_embed(
        "Cargo removido",
        discord.Color.red(),
        [
            ("Usuario", f"{usuario.mention} ({user_tag(usuario)})"),
            ("Cargo", role.mention),
            ("Motivo", reason),
        ],
    )
    await _send_transient(ctx, embed=embed, delay_seconds=0)


@bot.command(name="lock")
async def t_lock(ctx: commands.Context, canal: discord.VoiceChannel | discord.StageChannel | None = None):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "lock", can_manage_channels):
        return
    channel = canal
    if channel is None and ctx.author.voice:
        channel = ctx.author.voice.channel
    if channel is None:
        await _send_transient(ctx, "Entre em uma call ou informe o canal de voz.")
        return
    overwrite = channel.overwrites_for(channel.guild.default_role)
    if overwrite.connect is False:
        await _send_transient(ctx, "Canal ja esta bloqueado.")
        return
    overwrite.connect = False
    try:
        await channel.set_permissions(channel.guild.default_role, overwrite=overwrite, reason="Lock canal de voz")
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para bloquear este canal.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao bloquear o canal.")
        return
    await _send_transient(ctx, f"Canal bloqueado: {channel.mention}")


@bot.command(name="unlock", aliases=["unlok"])
async def t_unlock(ctx: commands.Context, canal: discord.VoiceChannel | discord.StageChannel | None = None):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "unlock", can_manage_channels):
        return
    channel = canal
    if channel is None and ctx.author.voice:
        channel = ctx.author.voice.channel
    if channel is None:
        await _send_transient(ctx, "Entre em uma call ou informe o canal de voz.")
        return
    overwrite = channel.overwrites_for(channel.guild.default_role)
    if overwrite.connect is True:
        await _send_transient(ctx, "Canal ja esta desbloqueado.")
        return
    overwrite.connect = True
    try:
        await channel.set_permissions(channel.guild.default_role, overwrite=overwrite, reason="Unlock canal de voz")
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para desbloquear este canal.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao desbloquear o canal.")
        return
    await _send_transient(ctx, f"Canal desbloqueado: {channel.mention}")


@bot.command(name="nuke")
async def t_nuke(ctx: commands.Context, *, motivo: str | None = None):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "nuke", can_manage_channels):
        return
    channel = ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None
    if channel is None:
        await _send_transient(ctx, "Comando disponivel apenas em canais de texto.")
        return
    reason = (motivo or "Nuke").strip() or "Nuke"
    try:
        new_channel = await channel.clone(reason=reason)
        await new_channel.edit(position=channel.position, category=channel.category, reason=reason)
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para recriar este canal.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao recriar o canal.")
        return
    await _send_transient(ctx, f"Canal recriado: {new_channel.mention}")
    try:
        await channel.delete(reason=reason)
    except (discord.Forbidden, discord.HTTPException):
        pass


@bot.command(name="purge")
async def t_purge(ctx: commands.Context, quantidade: int | None = None):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_clear_ready(ctx, guild_config, "purge"):
        return
    if ctx.channel is None:
        await _send_transient(ctx, "Comando disponivel apenas em canais de texto.")
        return
    max_to_delete = quantidade if quantidade and quantidade > 0 else None
    deleted_total = 0
    try:
        async for msg in ctx.channel.history(limit=500):
            if msg.author.id != ctx.author.id:
                continue
            try:
                await msg.delete()
            except discord.NotFound:
                pass
            deleted_total += 1
            if max_to_delete and deleted_total >= max_to_delete:
                break
    except discord.Forbidden:
        await _send_transient(ctx, "Sem permissao para apagar mensagens neste canal.")
        return
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao apagar mensagens.")
        return
    if deleted_total == 0:
        await _send_transient(ctx, "Nenhuma mensagem sua encontrada.")
        return
    await _send_transient(ctx, f"Apagadas {deleted_total} mensagens suas.")


@bot.command(name="setusername")
async def t_setusername(ctx: commands.Context, *, nome: str):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "setusername", is_admin):
        return
    try:
        await bot.user.edit(username=nome)
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao alterar o nome do bot.")
        return
    await _send_transient(ctx, "Nome do bot atualizado.")


@bot.command(name="setavatar")
async def t_setavatar(ctx: commands.Context):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "setavatar", is_admin):
        return
    if not ctx.message.attachments:
        await _send_transient(ctx, "Envie uma imagem valida.")
        return
    avatar = ctx.message.attachments[0]
    content_type = (avatar.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        await _send_transient(ctx, "O arquivo precisa ser uma imagem.")
        return
    try:
        data = await avatar.read()
    except discord.HTTPException:
        await _send_transient(ctx, "Nao foi possivel ler a imagem.")
        return
    try:
        await bot.user.edit(avatar=data)
    except discord.HTTPException:
        await _send_transient(ctx, "Falha ao alterar o avatar do bot.")
        return
    await _send_transient(ctx, "Avatar do bot atualizado.")


@bot.command(name="setbanner")
async def t_setbanner(ctx: commands.Context):
    guild_config = await get_guild_config(ctx.guild.id) if ctx.guild else None
    if not await _ensure_command_access(ctx, guild_config, "setbanner", is_admin):
        return
    if not ctx.message.attachments:
        await _send_transient(ctx, "Envie uma imagem valida.")
        return
    banner = ctx.message.attachments[0]
    content_type = (banner.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        await _send_transient(ctx, "O arquivo precisa ser uma imagem.")
        return
    try:
        data = await banner.read()
    except discord.HTTPException:
        await _send_transient(ctx, "Nao foi possivel ler a imagem.")
        return
    try:
        await bot.user.edit(banner=data)
    except (discord.Forbidden, discord.HTTPException):
        await _send_transient(ctx, "Falha ao alterar o banner do bot. Verifique Nitro.")
        return
    await _send_transient(ctx, "Banner do bot atualizado.")


@bot.event
async def on_command_error(ctx: commands.Context, error: commands.CommandError):
    if hasattr(ctx.command, "on_error"):
        return
    if isinstance(error, commands.CommandNotFound):
        await _send_transient(ctx, "Esse comando não existe.")
        await _safe_delete_command_message(ctx)
        return
    if isinstance(error, commands.MissingRequiredArgument):
        usage = PREFIX_USAGE.get(ctx.command.name) if ctx.command else None
        if usage:
            await _send_transient(ctx, f"Uso: {usage}")
            await _safe_delete_command_message(ctx)
        await _log_prefix_command(ctx, error)
        return
    if isinstance(error, commands.BadArgument):
        usage = PREFIX_USAGE.get(ctx.command.name) if ctx.command else None
        if usage:
            await _send_transient(ctx, f"Argumento invalido. Uso: {usage}")
            await _safe_delete_command_message(ctx)
        await _log_prefix_command(ctx, error)
        return
    await _safe_delete_command_message(ctx)
    await _log_prefix_command(ctx, error)


@bot.event
async def on_command_completion(ctx: commands.Context):
    await _safe_delete_command_message(ctx)
    await _log_prefix_command(ctx, None)
