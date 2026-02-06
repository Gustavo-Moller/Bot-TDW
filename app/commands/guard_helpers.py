"""
Command Guard Helpers

Utilities for validating command preconditions before execution.
Checks module enablement and command channel restrictions.
"""

from typing import Optional

import discord

from app.discord_helpers import ensure_command_channel
from app.utils import ensure_module_enabled, get_guild_config_for_interaction
from db.models import GuildConfig


async def ensure_command_ready(
    interaction: discord.Interaction, module_name: str, guild_config: GuildConfig
) -> bool:
    """Validate command preconditions: module enabled + proper channel.
    
    Args:
        interaction: Discord interaction context.
        module_name: Module name to check enablement for.
        guild_config: Guild configuration object.
        
    Returns:
        True if both module is enabled and command channel restriction passes,
        False otherwise (interaction already replied with error message).
    """
    if not await ensure_module_enabled(interaction, module_name, guild_config):
        return False
    if not await ensure_command_channel(interaction, guild_config):
        return False
    return True


async def get_ready_config(interaction: discord.Interaction, module_name: str) -> Optional[GuildConfig]:
    """Fetch guild config after validating command is ready to execute.
    
    Convenience wrapper combining get_guild_config_for_interaction with
    ensure_command_ready checks. Replies with error if checks fail.
    
    Args:
        interaction: Discord interaction context.
        module_name: Module name to check enablement for.
        
    Returns:
        GuildConfig if command is ready, None if validation failed.
    """
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_command_ready(interaction, module_name, guild_config):
        return None
    return guild_config
