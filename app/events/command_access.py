import discord

from app.bot_instance import bot
from app.utils import get_guild_config_for_interaction
from utils.permissions import is_config_admin

PUBLIC_COMMANDS = {"tempo-call", "top-call", "perfil"}


def apply_command_visibility() -> None:
    for command in bot.tree.walk_commands():
        if command.name in PUBLIC_COMMANDS:
            command.default_permissions = None
        else:
            command.default_permissions = discord.Permissions(administrator=True)


_previous_check = bot.tree.interaction_check

async def _interaction_check(interaction: discord.Interaction) -> bool:
    if _previous_check is not None:
        allowed = await _previous_check(interaction)
        if not allowed:
            return False
    command = getattr(interaction, "command", None)
    if command is None:
        return True
    if command.name in PUBLIC_COMMANDS:
        return True
    if interaction.guild is None:
        return False
    if isinstance(interaction.user, discord.Member) and interaction.guild.owner_id == interaction.user.id:
        return True
    guild_config = await get_guild_config_for_interaction(interaction)
    if is_config_admin(interaction.user, guild_config):
        return True
    return False


bot.tree.interaction_check = _interaction_check
