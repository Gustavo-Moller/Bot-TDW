"""
Health Check Command

Provides bot status and latency monitoring endpoints.
Returns gateway latency, total response time, and optional database query timing.
"""

import time
from typing import Optional

import discord
from discord import app_commands

from db import repositories as db
from app.bot_instance import bot
from app.commands.guard_helpers import get_ready_config
from app.utils import command_logger, safe_defer


@bot.tree.command(name="health", description="Verificar status e tempo de resposta")
@app_commands.describe(usar_db="Testar acesso ao banco de dados")
@command_logger("health")
async def health(interaction: discord.Interaction, usar_db: bool = True) -> None:
    """Health check command: monitor bot latency and database responsiveness.
    
    Args:
        interaction: Discord interaction context.
        usar_db: If True, include database query timing in results.
    """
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


async def _measure_db_ms(interaction: discord.Interaction, usar_db: bool) -> Optional[float]:
    """Measure SQLite query latency if enabled and in a guild context.
    
    Args:
        interaction: Discord interaction context.
        usar_db: Whether to perform database measurement.
        
    Returns:
        Database query time in milliseconds, or None if measurement skipped/failed.
    """
    if not usar_db or not interaction.guild:
        return None
    db_start = time.perf_counter()
    await db.get_counter_values(interaction.guild.id, interaction.user.id)
    return (time.perf_counter() - db_start) * 1000


def _build_health_description(latency_ms: float, total_ms: float, db_ms: Optional[float]) -> str:
    """Format health check results as embeddable description text.
    
    Args:
        latency_ms: Gateway latency in milliseconds.
        total_ms: Total command execution time in milliseconds.
        db_ms: Database query time in milliseconds (may be None).
        
    Returns:
        Formatted description string with health metrics.
    """
    description = f"Latencia gateway: {latency_ms:.0f}ms\nTempo total: {total_ms:.1f}ms"
    if db_ms is not None:
        description += f"\nSQLite: {db_ms:.1f}ms"
    return description


def _build_health_embed(description: str) -> discord.Embed:
    """Create a green-colored embed for health check output.
    
    Args:
        description: Embed description text with metrics.
        
    Returns:
        Formatted discord.Embed ready for sending.
    """
    return discord.Embed(
        title="Health check",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
        description=description,
    )

