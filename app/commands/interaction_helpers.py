"""
Discord Interaction Helpers

Utilities for working with Discord interactions, member resolution,
and automatic followup message deletion based on guild config.
"""

import asyncio
from typing import Optional

import discord

import config
from db.models import GuildConfig


async def ensure_guild_interaction(
    interaction: discord.Interaction,
    message: str = "Comando disponivel apenas em servidor.",
) -> bool:
    """Validate that interaction occurred within a guild context.
    
    Args:
        interaction: Discord interaction to validate.
        message: Error message to send if not in a guild.
        
    Returns:
        True if in a guild, False if in DM (error message sent).
    """
    if interaction.guild is not None:
        return True
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)
    return False


def resolve_member(
    interaction: discord.Interaction, usuario: Optional[discord.Member]
) -> Optional[discord.Member]:
    """Resolve member from optional argument or fall back to interaction user.
    
    Args:
        interaction: Discord interaction context.
        usuario: Optional member argument (may be None).
        
    Returns:
        Discord member object if user is a member, None if DM user or fetch failed.
    """
    member = usuario or interaction.user
    return member if isinstance(member, discord.Member) else None


def _get_command_delete_seconds(guild_config: Optional[GuildConfig]) -> int:
    """Get configured command response auto-delete duration in seconds.
    
    Falls back to DEFAULT_COMMAND_DELETE_SECONDS if guild_config is None.
    Ensures result is always non-negative.
    
    Args:
        guild_config: GuildConfig instance (may be None).
        
    Returns:
        Auto-delete duration in seconds (>= 0). 0 means no auto-deletion.
    """
    default_seconds = int(getattr(config, "DEFAULT_COMMAND_DELETE_SECONDS", 0) or 0)
    if guild_config is None:
        return max(0, default_seconds)
    value = int(getattr(guild_config, "command_delete_seconds", default_seconds) or 0)
    return max(0, value)


async def send_public_followup(
    interaction: discord.Interaction,
    guild_config: Optional[GuildConfig],
    *,
    content: Optional[str] = None,
    embed: Optional[discord.Embed] = None,
) -> None:
    """Send a public followup message with optional auto-deletion.
    
    Sends message and automatically deletes it after configured delay
    (command_delete_seconds from guild config). Errors during deletion
    are silently caught (common if message/bot deleted first).
    
    Args:
        interaction: Discord interaction context.
        guild_config: Guild configuration (may be None).
        content: Message text content (optional).
        embed: Discord embed object (optional).
    """
    msg = await interaction.followup.send(content=content, embed=embed, wait=True)
    delete_seconds = _get_command_delete_seconds(guild_config)
    if delete_seconds <= 0:
        return
    await asyncio.sleep(delete_seconds)
    try:
        await msg.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return
