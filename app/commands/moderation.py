import time
import asyncio

import discord
from discord import app_commands

import config
from app import db
from app.bot_instance import bot
from app.discord_helpers import ensure_command_channel, ensure_punishment_role, log_punishment
from app.utils import (
    can_use_ban_command,
    can_use_mod_commands,
    command_logger,
    hierarchy_blocked,
    parse_duration_to_seconds,
    safe_defer,
    set_voice_mute,
    user_tag,
)


async def _send_ephemeral(interaction: discord.Interaction, content: str) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True)
    else:
        await interaction.response.send_message(content, ephemeral=True)


async def _ensure_mod_access(interaction: discord.Interaction, target: discord.Member) -> bool:
    if not can_use_mod_commands(interaction.user):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await _send_ephemeral(interaction, "Nao posso mutar este usuario.")
        return False
    return True


async def _ensure_ban_access(interaction: discord.Interaction, target: discord.Member) -> bool:
    if not can_use_ban_command(interaction.user):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await _send_ephemeral(interaction, "Nao posso banir este usuario.")
        return False
    return True


async def _ensure_unban_access(interaction: discord.Interaction) -> bool:
    if not can_use_ban_command(interaction.user):
        await _send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    return True


@bot.tree.command(name="castigo", description="Castigo: nao escrever e nao falar")
@app_commands.describe(usuario="Usuario a ser castigado", tempo="Ex: 10m, 2h, 1d", motivo="Motivo")
@command_logger("castigo")
async def castigo(
    interaction: discord.Interaction, usuario: discord.Member, tempo: str | None = None, motivo: str = ""
):
    if not await ensure_command_channel(interaction):
        return
    if not await _ensure_mod_access(interaction, usuario):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        return
    await safe_defer(interaction)

    role = await ensure_punishment_role(
        interaction.guild, config.CASTIGO_ROLE_NAME, config.CASTIGO_ROLE_ID, "castigo"
    )
    if role in usuario.roles:
        await interaction.followup.send("Este usuario ja esta em castigo.", ephemeral=True)
        return

    existing = db.get_mute(interaction.guild.id, usuario.id)
    if existing and existing.get("role") == "castigo":
        await interaction.followup.send("Este usuario ja esta em castigo.", ephemeral=True)
        return

    duration_seconds = parse_duration_to_seconds(tempo)
    if tempo and duration_seconds is None:
        await interaction.followup.send("Tempo invalido. Use 10m, 2h, 1d.", ephemeral=True)
        return

    reason = motivo.strip()
    await usuario.add_roles(role, reason=reason)
    if usuario.voice and usuario.voice.channel:
        await set_voice_mute(usuario, True)

    expires_at = time.time() + duration_seconds if duration_seconds else None
    db.upsert_mute(interaction.guild.id, usuario.id, "castigo", expires_at, reason)

    embed = discord.Embed(
        title="Usuario em castigo",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=f"{usuario.mention} ({user_tag(usuario)})", inline=False)
    embed.add_field(name="Motivo", value=reason, inline=False)
    if duration_seconds:
        embed.add_field(name="Tempo", value=tempo, inline=False)
    else:
        embed.add_field(name="Tempo", value="Permanente", inline=False)

    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Castigo aplicado",
        discord.Color.orange(),
        f"{usuario.mention} castigado por {interaction.user.mention}\nMotivo: {reason}",
    )


@bot.tree.command(name="mutar", description="Mutar: apenas sem falar")
@app_commands.describe(usuario="Usuario a ser mutado", tempo="Ex: 10m, 2h, 1d", motivo="Motivo")
@command_logger("mutar")
async def mutar(
    interaction: discord.Interaction, usuario: discord.Member, tempo: str | None = None, motivo: str = ""
):
    if not await ensure_command_channel(interaction):
        return
    if not await _ensure_mod_access(interaction, usuario):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        return
    await safe_defer(interaction)

    role = await ensure_punishment_role(
        interaction.guild, config.MUTADO_ROLE_NAME, config.MUTADO_ROLE_ID, "mutado"
    )
    if role not in usuario.roles:
        reason = motivo.strip()
        duration_seconds = parse_duration_to_seconds(tempo)
        if tempo and duration_seconds is None:
            await interaction.followup.send("Tempo invalido. Use 10m, 2h, 1d.", ephemeral=True)
            return

        existing = db.get_mute(interaction.guild.id, usuario.id)
        if existing and existing.get("role") == "mutado":
            await interaction.followup.send("Este usuario ja esta mutado.", ephemeral=True)
            return

        await usuario.add_roles(role, reason=reason)
        if usuario.voice and usuario.voice.channel:
            await set_voice_mute(usuario, True)

        expires_at = time.time() + duration_seconds if duration_seconds else None
        db.upsert_mute(interaction.guild.id, usuario.id, "mutado", expires_at, reason)

        embed = discord.Embed(
            title="Usuario mutado",
            color=discord.Color.orange(),
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Usuario", value=f"{usuario.mention} ({user_tag(usuario)})", inline=False)
        embed.add_field(name="Motivo", value=reason, inline=False)
        if duration_seconds:
            embed.add_field(name="Tempo", value=tempo, inline=False)
        else:
            embed.add_field(name="Tempo", value="Permanente", inline=False)

        await interaction.followup.send(embed=embed)

        await log_punishment(
            interaction.guild,
            "Mute aplicado",
            discord.Color.orange(),
            f"{usuario.mention} mutado por {interaction.user.mention}\nMotivo: {reason}",
        )
        return

    await interaction.followup.send("Este usuario ja esta mutado.", ephemeral=True)


@bot.tree.command(name="unmute", description="Remover castigo ou mute")
@app_commands.describe(usuario="Usuario a ser desmutado", motivo="Motivo")
@command_logger("unmute")
async def unmute(interaction: discord.Interaction, usuario: discord.Member, motivo: str | None = None):
    if not await ensure_command_channel(interaction):
        return
    if not await _ensure_mod_access(interaction, usuario):
        return
    await safe_defer(interaction)

    role_castigo = await ensure_punishment_role(
        interaction.guild, config.CASTIGO_ROLE_NAME, config.CASTIGO_ROLE_ID, "castigo"
    )
    role_mutado = await ensure_punishment_role(
        interaction.guild, config.MUTADO_ROLE_NAME, config.MUTADO_ROLE_ID, "mutado"
    )
    removed_roles = []
    reason = motivo or "Sem motivo"
    if role_castigo in usuario.roles:
        await usuario.remove_roles(role_castigo, reason=reason)
        removed_roles.append("castigo")
    if role_mutado in usuario.roles:
        await usuario.remove_roles(role_mutado, reason=reason)
        removed_roles.append("mutado")
    if usuario.voice and usuario.voice.channel:
        await set_voice_mute(usuario, False)
    if not removed_roles:
        await interaction.followup.send("Este usuario nao esta punido.", ephemeral=True)
        return

    db.delete_mute(interaction.guild.id, usuario.id)

    embed = discord.Embed(
        title="Punicao removida",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=f"{usuario.mention} ({user_tag(usuario)})", inline=False)
    embed.add_field(name="Removido", value=", ".join(removed_roles), inline=False)
    embed.add_field(name="Motivo", value=reason, inline=False)

    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Punicao removida",
        discord.Color.green(),
        f"{usuario.mention} despunido por {interaction.user.mention}\nMotivo: {reason}",
    )


@bot.tree.command(name="ban", description="Banir um usuario")
@app_commands.describe(usuario="Usuario a ser banido", motivo="Motivo", apagar_mensagens="Dias para apagar mensagens (0-7)")
@command_logger("ban")
async def ban(
    interaction: discord.Interaction,
    usuario: discord.Member,
    motivo: str = "",
    apagar_mensagens: app_commands.Range[int, 0, 7] = 0,
):
    if not await ensure_command_channel(interaction):
        return
    if not await _ensure_ban_access(interaction, usuario):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        return
    await safe_defer(interaction)

    await interaction.guild.ban(usuario, reason=reason, delete_message_days=apagar_mensagens)

    embed = discord.Embed(
        title="Usuario banido",
        color=discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=f"{usuario.mention} ({user_tag(usuario)})", inline=False)
    embed.add_field(name="Motivo", value=reason, inline=False)
    embed.add_field(name="Apagar mensagens", value=str(apagar_mensagens), inline=False)

    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Ban aplicado",
        discord.Color.red(),
        f"{usuario.mention} banido por {interaction.user.mention}\nMotivo: {reason}",
    )


@bot.tree.command(name="unban", description="Desbanir um usuario")
@app_commands.describe(usuario_id="ID do usuario banido", motivo="Motivo")
@command_logger("unban")
async def unban(
    interaction: discord.Interaction,
    usuario_id: str,
    motivo: str = "",
):
    if not await ensure_command_channel(interaction):
        return
    if not await _ensure_unban_access(interaction):
        return
    reason = motivo.strip()
    if not reason:
        await _send_ephemeral(interaction, "Motivo obrigatorio.")
        return
    await safe_defer(interaction)
    raw_id = usuario_id.strip().lstrip("<@!").rstrip(">")
    if not raw_id.isdigit():
        await interaction.followup.send("ID invalido. Use apenas numeros.", ephemeral=True)
        return
    user_obj = discord.Object(id=int(raw_id))
    try:
        ban_entry = await interaction.guild.fetch_ban(user_obj)
    except discord.NotFound:
        await interaction.followup.send("Usuario nao esta banido.", ephemeral=True)
        return
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para desbanir usuarios.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao buscar banimento. Tente de novo.", ephemeral=True)
        return

    try:
        await interaction.guild.unban(ban_entry.user, reason=reason)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para desbanir usuarios.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao desbanir usuario. Tente de novo.", ephemeral=True)
        return

    embed = discord.Embed(
        title="Usuario desbanido",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=f"{ban_entry.user.mention} ({ban_entry.user.id})", inline=False)
    embed.add_field(name="Motivo", value=reason, inline=False)
    await interaction.followup.send(embed=embed)

    await log_punishment(
        interaction.guild,
        "Unban aplicado",
        discord.Color.green(),
        f"{ban_entry.user.mention} desbanido por {interaction.user.mention}\nMotivo: {reason}",
    )


@bot.tree.command(name="limpar", description="Limpar mensagens do canal")
@app_commands.describe(quantidade="Quantidade de mensagens (1-200)")
@command_logger("limpar")
async def limpar(interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 200]):
    if not interaction.response.is_done():
        try:
            await interaction.response.defer(ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            pass
    perms = interaction.user.guild_permissions
    if not (perms.administrator or perms.manage_messages):
        await interaction.followup.send("Sem permissao para limpar mensagens.", ephemeral=True)
        return
    remaining = quantidade
    total_deleted = 0
    try:
        while remaining > 0:
            batch_size = min(remaining, config.CLEAR_PURGE_BATCH_SIZE)
            deleted = await interaction.channel.purge(limit=batch_size)
            total_deleted += len(deleted)
            remaining -= batch_size
            if remaining > 0:
                await asyncio.sleep(config.CLEAR_PURGE_BATCH_DELAY_SECONDS)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para apagar mensagens neste canal.", ephemeral=True)
        return
    except discord.NotFound:
        await interaction.followup.send("Algumas mensagens ja foram apagadas.", ephemeral=True)
        return
    await interaction.followup.send(f"Apagadas {total_deleted} mensagens.", ephemeral=True)


@bot.tree.command(name="limparall", description="Limpar todas as mensagens do canal")
@command_logger("limparall")
async def limparall(interaction: discord.Interaction):
    if not interaction.response.is_done():
        try:
            await interaction.response.defer(ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            pass
    perms = interaction.user.guild_permissions
    if not (perms.administrator or perms.manage_messages):
        await interaction.followup.send("Sem permissao para limpar mensagens.", ephemeral=True)
        return
    try:
        deleted = await interaction.channel.purge(limit=None, bulk=False)
    except discord.Forbidden:
        await interaction.followup.send("Sem permissao para apagar mensagens neste canal.", ephemeral=True)
        return
    except discord.NotFound:
        await interaction.followup.send("Algumas mensagens ja foram apagadas.", ephemeral=True)
        return
    except discord.HTTPException:
        await interaction.followup.send("Falha ao apagar mensagens.", ephemeral=True)
        return
    await interaction.followup.send(f"Apagadas {len(deleted)} mensagens.", ephemeral=True)
