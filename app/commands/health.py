import time

import discord
from discord import app_commands

from app import db
from app.bot_instance import bot
from app.commands.guard_helpers import get_ready_config
from app.utils import command_logger, safe_defer


@bot.tree.command(name="health", description="Verificar status e tempo de resposta")
@app_commands.describe(usar_db="Testar acesso ao banco de dados")
@command_logger("health")
async def health(interaction: discord.Interaction, usar_db: bool = True):
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction)
    start = time.perf_counter()
    db_ms = await _measure_db_ms(interaction, usar_db)
    total_ms = (time.perf_counter() - start) * 1000
    latency_ms = bot.latency * 1000

    description = _build_health_description(latency_ms, total_ms, db_ms)
    embed = _build_health_embed(description)
    await interaction.followup.send(embed=embed, ephemeral=True)


async def _measure_db_ms(interaction: discord.Interaction, usar_db: bool) -> float | None:
    if not usar_db or not interaction.guild:
        return None
    db_start = time.perf_counter()
    await db.get_counter_values(interaction.guild.id, interaction.user.id)
    return (time.perf_counter() - db_start) * 1000


def _build_health_description(latency_ms: float, total_ms: float, db_ms: float | None) -> str:
    description = f"Latencia gateway: {latency_ms:.0f}ms\nTempo total: {total_ms:.1f}ms"
    if db_ms is not None:
        description += f"\nSQLite: {db_ms:.1f}ms"
    return description


def _build_health_embed(description: str) -> discord.Embed:
    return discord.Embed(
        title="Health check",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
        description=description,
    )
