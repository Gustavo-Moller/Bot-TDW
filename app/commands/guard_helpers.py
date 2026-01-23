import discord

from app.discord_helpers import ensure_command_channel
from app.utils import ensure_module_enabled, get_guild_config_for_interaction


async def ensure_command_ready(
    interaction: discord.Interaction, module_name: str, guild_config
) -> bool:
    if not await ensure_module_enabled(interaction, module_name, guild_config):
        return False
    if not await ensure_command_channel(interaction, guild_config):
        return False
    return True


async def get_ready_config(interaction: discord.Interaction, module_name: str):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_command_ready(interaction, module_name, guild_config):
        return None
    return guild_config
