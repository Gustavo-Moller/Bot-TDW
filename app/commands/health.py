import time

import discord
from discord import app_commands

from app import db
from app.bot_instance import bot
from app.utils import command_logger, safe_defer


@bot.tree.command(name="health", description="Verificar status e tempo de resposta")
@app_commands.describe(usar_db="Testar acesso ao banco de dados")
@command_logger("health")
async def health(interaction: discord.Interaction, usar_db: bool = True):
    await safe_defer(interaction)
    start = time.perf_counter()
    db_ms = None
    if usar_db and interaction.guild:
        db_start = time.perf_counter()
        await db.get_counter_values(interaction.guild.id, interaction.user.id)
        db_ms = (time.perf_counter() - db_start) * 1000
    total_ms = (time.perf_counter() - start) * 1000
    latency_ms = bot.latency * 1000

    description = f"Latencia gateway: {latency_ms:.0f}ms\nTempo total: {total_ms:.1f}ms"
    if db_ms is not None:
        description += f"\nSQLite: {db_ms:.1f}ms"

    embed = discord.Embed(
        title="Health check",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
        description=description,
    )
    await interaction.followup.send(embed=embed, ephemeral=True)
