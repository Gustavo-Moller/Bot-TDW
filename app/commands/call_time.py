"""
Call Time Commands

Track and display member voice call duration statistics.
Includes commands to view total time, top 5 members, and reset tracking.
"""

import asyncio
from typing import Optional

import discord

from db import repositories as db
from app.bot_instance import bot
from app.commands.interaction_helpers import (
    ensure_guild_interaction,
    resolve_member,
    send_public_followup,
)
from app.commands.guard_helpers import get_ready_config
from app.utils import (
    can_manage_messages,
    command_logger,
    safe_defer,
)
from app.voice.time import format_duration, reset_voice_tracking


async def _send_timed_embed(interaction: discord.Interaction, embed: discord.Embed, seconds: int) -> None:
    """Send embed and automatically delete it after specified delay.
    
    Args:
        interaction: Discord interaction context.
        embed: Discord embed to send.
        seconds: Seconds to wait before deletion (0 = no deletion).
    """
    msg = await interaction.followup.send(embed=embed, wait=True)
    await asyncio.sleep(max(0, int(seconds)))
    try:
        await msg.delete()
    except (discord.Forbidden, discord.NotFound):
        pass


def _build_call_embed(title: str, color: discord.Color) -> discord.Embed:
    """Create embed for call time display.
    
    Args:
        title: Embed title.
        color: Embed color indicator.
        
    Returns:
        Formatted discord.Embed.
    """
    return discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )


@bot.tree.command(name="tempo-call", description="Ver seu tempo acumulado em call")
@command_logger("tempo-call")
async def tempo_call(interaction: discord.Interaction) -> None:
    """Display user's total accumulated voice call time.
    
    Args:
        interaction: Discord interaction context.
    """
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction)
    if not await ensure_guild_interaction(interaction):
        return

    member = resolve_member(interaction, None)
    if member is None:
        await interaction.followup.send("Nao consegui carregar este usuario.", ephemeral=True)
        return

    total_seconds = await db.get_voice_time_total(interaction.guild.id, member.id)
    total_text = format_duration(total_seconds)
    min_seconds = int(getattr(guild_config, "voice_call_min_seconds", 0) or 0)
    min_minutes = max(0, int(min_seconds // 60))

    embed = _build_call_embed("Tempo em call", discord.Color.blue())
    embed.add_field(name="Usuario", value=member.mention, inline=False)
    embed.add_field(name="Total acumulado", value=total_text, inline=False)
    embed.set_footer(text=f"Conta apenas sessoes >= {min_minutes} min.")
    delete_seconds = int(getattr(guild_config, "call_time_delete_seconds", 0) or 0)
    await _send_timed_embed(interaction, embed, delete_seconds)


@bot.tree.command(name="top-call", description="Top 5 tempo em call")
@command_logger("top-call")
async def top_call(interaction: discord.Interaction) -> None:
    """Display top 5 members by voice call time.
    
    Args:
        interaction: Discord interaction context.
    """
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction)
    if not await ensure_guild_interaction(interaction):
        return

    rows = await db.get_top_voice_time(interaction.guild.id, limit=5)
    if not rows:
        await send_public_followup(
            interaction, guild_config, content="Ainda nao ha dados de tempo em call."
        )
        return

    lines = []
    for idx, (user_id, total_seconds) in enumerate(rows, start=1):
        member = interaction.guild.get_member(int(user_id))
        user_text = member.mention if member else f"<@{user_id}>"
        lines.append(f"{idx}. {user_text} - {format_duration(int(total_seconds))}")

    embed = _build_call_embed("Top 5 tempo em call", discord.Color.purple())
    embed.description = "\n".join(lines)
    delete_seconds = int(getattr(guild_config, "top_call_delete_seconds", 0) or 0)
    await _send_timed_embed(interaction, embed, delete_seconds)


@bot.tree.command(name="reset-call", description="Resetar tempo em call de um usuario")
@command_logger("reset-call")
async def reset_call(interaction: discord.Interaction, usuario: Optional[discord.Member] = None) -> None:
    """Reset voice call time tracking for a user.
    
    Requires manage_messages permission. Resets both database and tracking state.
    
    Args:
        interaction: Discord interaction context.
        usuario: Target member (defaults to interaction user).
    """
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(interaction.user, guild_config):
        await interaction.response.send_message(
            "Sem permissao para resetar tempo em call.", ephemeral=True
        )
        return
    await safe_defer(interaction)
    if not await ensure_guild_interaction(interaction):
        return

    target = resolve_member(interaction, usuario)
    if target is None:
        await interaction.followup.send("Nao consegui carregar este usuario.", ephemeral=True)
        return

    await db.reset_voice_time(interaction.guild.id, target.id)
    await reset_voice_tracking(target)
    await send_public_followup(
        interaction, guild_config, content=f"Tempo em call de {target.mention} resetado."
    )

