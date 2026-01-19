import traceback

import discord
from discord import app_commands

from app.bot_instance import bot
from app.discord_helpers import LOGS_ERROS, ensure_log_channel
from db.repositories import get_guild_config


def _truncate(text: str, limit: int = 1000) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3]}..."


def _extract_guild(*args, **kwargs) -> discord.Guild | None:
    for value in list(args) + list(kwargs.values()):
        if isinstance(value, discord.Guild):
            return value
        guild = getattr(value, "guild", None)
        if isinstance(guild, discord.Guild):
            return guild
    return None


async def _log_error(guild: discord.Guild, title: str, description: str, guild_config) -> None:
    if not getattr(guild_config, "anti_crash_enabled", True):
        return
    if not getattr(guild_config, "anti_crash_log", True):
        return
    channel = await ensure_log_channel(guild, LOGS_ERROS, guild_config=guild_config)
    if channel is None:
        return
    embed = discord.Embed(
        title=title,
        description=_truncate(description, 2048),
        color=discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    await channel.send(embed=embed)


@bot.event
async def on_error(event: str, *args, **kwargs):
    guild = _extract_guild(*args, **kwargs)
    if guild is None:
        return
    guild_config = await get_guild_config(guild.id)
    traceback_text = traceback.format_exc(limit=4)
    description = f"Evento: {event}\n```{_truncate(traceback_text, 1500)}```"
    await _log_error(guild, "Erro de evento", description, guild_config)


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
            await interaction.response.send_message("Sem permissao para usar este comando.", ephemeral=True)
        return

    if interaction.response.is_done():
        try:
            await interaction.followup.send(
                "Ocorreu um erro ao executar o comando.", ephemeral=True
            )
        except discord.HTTPException:
            pass
    else:
        await interaction.response.send_message(
            "Ocorreu um erro ao executar o comando.", ephemeral=True
        )

    if guild and guild_config:
        command_name = getattr(getattr(interaction, "command", None), "name", "desconhecido")
        traceback_text = "".join(traceback.format_exception_only(type(error), error)).strip()
        description = f"Comando: /{command_name}\nErro: {traceback_text}"
        await _log_error(guild, "Erro de comando", description, guild_config)
