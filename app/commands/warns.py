import discord
from discord import app_commands
import logging
from datetime import datetime, timezone

from app.bot_instance import bot
from db import repositories
from app.commands.moderation_helpers import has_command_role, build_embed

logger = logging.getLogger(__name__)


@app_commands.command(name="warn", description="Aplica um aviso a um usuário")
@app_commands.describe(user="Usuário", reason="Motivo do aviso")
async def warn(interaction: discord.Interaction, user: discord.User, reason: str):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):
        await interaction.followup.send(
            "Você não tem permissão para usar este comando.", ephemeral=True
        )
        return

    warn_id, warn_count = repositories.add_warn(
        interaction.guild_id, user.id, interaction.user.id, reason
    )

    # Verifica limite e aplica punição
    warn_limit = int(getattr(guild_config, "warn_limit", 3) or 3)
    warn_action = str(getattr(guild_config, "warn_action", "timeout") or "timeout").lower()
    punishment_msg = ""
    
    if warn_count >= warn_limit:
        punishment_applied = False
        try:
            if warn_action == "kick":
                await interaction.guild.kick(user, reason=f"Atingiu limite de {warn_limit} avisos")
                punishment_msg = f"\n**Punição Automática:** Kick aplicado (Limite {warn_limit} atingido)"
                punishment_applied = True
            elif warn_action == "ban":
                await interaction.guild.ban(user, reason=f"Atingiu limite de {warn_limit} avisos")
                punishment_msg = f"\n**Punição Automática:** Ban aplicado (Limite {warn_limit} atingido)"
                punishment_applied = True
            elif warn_action == "timeout":
                # Timeout de 24 horas por padrão
                until_dt = datetime.now(timezone.utc) + discord.utils.timedelta(days=1)
                await user.timeout(until_dt, reason=f"Atingiu limite de {warn_limit} avisos")
                punishment_msg = f"\n**Punição Automática:** Timeout (24h) aplicado (Limite {warn_limit} atingido)"
                punishment_applied = True
                
            if punishment_applied:
                # Opcional: Limpar warns após punição? Por enquanto mantemos o histórico.
                pass
                
        except (discord.Forbidden, discord.HTTPException) as e:
            punishment_msg = f"\n**Falha na Punição Automática:** {warn_action} (Erro: {e})"

    # Tenta avisar o usuário na DM
    dm_status = " (DM enviada)"
    try:
        dm_embed = build_embed(
            title=f"Você recebeu um aviso em {interaction.guild.name}",
            color=discord.Color.orange(),
            fields=[
                ("Motivo", reason),
                ("Admin", interaction.user.mention),
                ("Total de Avisos", f"{warn_count}/{warn_limit}"),
                ("Data", discord.utils.format_dt(discord.utils.utcnow())),
            ],
        )
        if punishment_msg:
             dm_embed.add_field(name="Punição Automática", value=punishment_msg.strip(), inline=False)
             
        await user.send(embed=dm_embed)
    except (discord.Forbidden, discord.HTTPException):
        dm_status = " (DM bloqueada)"

    embed = build_embed(
        title="Aviso Aplicado",
        color=discord.Color.orange(),
        fields=[
            ("Usuário", f"{user.mention} ({user.id})"),
            ("Motivo", reason),
            ("ID do Aviso", str(warn_id)),
            ("Contagem", f"{warn_count}/{warn_limit}"),
            ("Status", f"Registrado{dm_status}{punishment_msg}"),
        ],
    )
    await interaction.followup.send(embed=embed)


@app_commands.command(name="warns", description="Lista os avisos de um usuário")
@app_commands.describe(user="Usuário")
async def list_warns(interaction: discord.Interaction, user: discord.User):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):  # Use same permission
        await interaction.followup.send("Você não tem permissão.", ephemeral=True)
        return

    warns = repositories.list_warns(interaction.guild_id, user.id, limit=20)

    if not warns:
        await interaction.followup.send(
            f"{user.mention} não possui avisos.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title=f"Avisos de {user.name}",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )
    
    for w in warns:
        try:
            dt = datetime.fromtimestamp(float(w["created_at"]), tz=timezone.utc)
            date_str = discord.utils.format_dt(dt, "R")
        except:
            date_str = "Data inválida"
            
        embed.add_field(
            name=f"ID: {w['id']} | Admin: <@{w['admin_id']}>",
            value=f"**Motivo:** {w['reason']}\n**Data:** {date_str}",
            inline=False,
        )

    await interaction.followup.send(embed=embed)


@app_commands.command(name="unwarn", description="Remove um aviso específico por ID")
@app_commands.describe(warn_id="ID do aviso")
async def unwarn(interaction: discord.Interaction, warn_id: int):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):
        await interaction.followup.send("Você não tem permissão.", ephemeral=True)
        return

    success = repositories.remove_warn(warn_id, interaction.guild_id)

    if success:
        await interaction.followup.send(
            f"Aviso **#{warn_id}** removido com sucesso.", ephemeral=True
        )
    else:
        await interaction.followup.send(
            f"Aviso **#{warn_id}** não encontrado.", ephemeral=True
        )


@app_commands.command(name="clearwarns", description="Limpa TODOS os avisos de um usuário")
@app_commands.describe(user="Usuário")
async def clearwarns(interaction: discord.Interaction, user: discord.User):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):
        await interaction.followup.send("Você não tem permissão.", ephemeral=True)
        return

    count = repositories.clear_warns(interaction.guild_id, user.id)
    
    await interaction.followup.send(
        f"Foram removidos **{count}** avisos de {user.mention}.", ephemeral=True
    )


bot.tree.add_command(warn)
bot.tree.add_command(list_warns)
bot.tree.add_command(unwarn)
bot.tree.add_command(clearwarns)
