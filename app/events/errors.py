import discord
from discord import app_commands

from app.bot_instance import bot
from app.events.error_helpers import extract_guild, log_command_error, log_event_error
from db.repositories import get_guild_config

_PERMISSION_MESSAGE = "Sem permissao para usar este comando."
_COMMAND_ERROR_MESSAGE = "Ocorreu um erro ao executar o comando."


async def _send_interaction_error(interaction: discord.Interaction, message: str) -> None:
    if interaction.response.is_done():
        try:
            await interaction.followup.send(message, ephemeral=True)
        except discord.HTTPException:
            pass
    else:
        try:
            await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException:
            pass


@bot.event
async def on_error(event: str, *args, **kwargs):
    guild = extract_guild(*args, **kwargs)
    if guild is None:
        return
    await log_event_error(guild, event)


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    guild = interaction.guild
    guild_config = None
    if guild:
        guild_config = await get_guild_config(guild.id)
        if not getattr(guild_config, "anti_crash_enabled", True):
            return

    if isinstance(error, app_commands.CheckFailure):
        if not interaction.response.is_done():
            await interaction.response.send_message(_PERMISSION_MESSAGE, ephemeral=True)
        return

    await _send_interaction_error(interaction, _COMMAND_ERROR_MESSAGE)

    if guild and guild_config:
        await log_command_error(interaction, error, guild_config)
