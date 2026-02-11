"""
Recruitment Commands

Commands to manually recruit users and view recruitment stats.
"""

import discord
from discord import app_commands
from app.bot_instance import bot
from app.utils import (
    command_logger,
    safe_defer,
)
from app.commands.guard_helpers import get_ready_config
from app.commands.interaction_helpers import (
    ensure_guild_interaction,
)
from db.repositories import recruitment
from typing import Optional


@bot.tree.command(name="recrutar", description="Vincular um usuário como seu recrutado (se ele não tiver recrutador)")
@app_commands.describe(usuario="Usuário que você recrutou")
@command_logger("recrutar")
async def recrutar(interaction: discord.Interaction, usuario: discord.Member) -> None:
    """Manually link a recruit."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return

    if not await ensure_guild_interaction(interaction):
        return
    
    await safe_defer(interaction, ephemeral=True)

    if usuario.id == interaction.user.id:
        await interaction.followup.send("❌ Você não pode recrutar a si mesmo.", ephemeral=True)
        return
    
    if usuario.bot:
        await interaction.followup.send("❌ Você não pode recrutar bots.", ephemeral=True)
        return

    # Check if already recruited
    existing_recruiter = recruitment.get_recruiter(interaction.guild.id, usuario.id)
    if existing_recruiter:
        await interaction.followup.send(
            f"❌ {usuario.mention} já tem um recrutador vinculado.",
            ephemeral=True
        )
        return

    success = recruitment.add_recruit(
        interaction.guild.id,
        interaction.user.id,
        usuario.id,
        "manual_command"
    )

    if success:
        await interaction.followup.send(
            f"✅ Sucesso! {usuario.mention} foi vinculado como seu recrutado.",
            ephemeral=True
        )
    else:
        await interaction.followup.send(
            "❌ Falha ao vincular. Tente novamente.",
            ephemeral=True
        )


@bot.tree.command(name="recrutamentos", description="Ver quantos usuários alguém recrutou")
@app_commands.describe(usuario="Usuário para consultar (opcional)")
@command_logger("recrutamentos")
async def recrutamentos(interaction: discord.Interaction, usuario: Optional[discord.Member] = None) -> None:
    """Check recruitment count."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return

    target = usuario or interaction.user
    count = recruitment.count_recruits(interaction.guild.id, target.id)
    
    await interaction.response.send_message(
        f"📊 **{target.display_name}** recrutou **{count}** membros.",
        ephemeral=True
    )


@bot.tree.command(name="top-recrutadores", description="Ranking de quem mais recrutou")
@command_logger("top-recrutadores")
async def top_recrutadores(interaction: discord.Interaction) -> None:
    """Show top recruiters."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    
    top = recruitment.get_top_recruiters(interaction.guild.id, limit=10)
    
    if not top:
        await interaction.response.send_message("Nenhum registro de recrutamento ainda.", ephemeral=True)
        return

    lines = []
    for i, (recruiter_id, count) in enumerate(top, 1):
        mention = f"<@{recruiter_id}>"
        lines.append(f"{i}. {mention} — **{count}** recrutados")
    
    embed = discord.Embed(
        title="🏆 Top Recrutadores",
        description="\n".join(lines),
        color=discord.Color.gold()
    )
    await interaction.response.send_message(embed=embed)
