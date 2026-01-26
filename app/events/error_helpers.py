import time
import traceback

import discord

from app.discord_helpers import LOGS_ERROS, ensure_log_channel
from db.repositories import get_guild_config
from utils.text import truncate_text


def extract_guild(*args, **kwargs) -> discord.Guild | None:
    for value in list(args) + list(kwargs.values()):
        if isinstance(value, discord.Guild):
            return value
        guild = getattr(value, "guild", None)
        if isinstance(guild, discord.Guild):
            return guild
    return None


async def log_event_error(guild: discord.Guild, event: str) -> None:
    guild_config = await get_guild_config(guild.id)
    await _log_error(guild, "Erro de evento", _event_description(event), guild_config)


async def log_command_error(
    interaction: discord.Interaction, error: Exception, guild_config
) -> None:
    command_name = getattr(getattr(interaction, "command", None), "name", "desconhecido")
    traceback_text = "".join(traceback.format_exception_only(type(error), error)).strip()
    description = f"Comando: /{command_name}\nErro: {traceback_text}"
    await _log_error(interaction.guild, "Erro de comando", description, guild_config)


def _is_error_logging_enabled(guild_config) -> bool:
    return bool(getattr(guild_config, "anti_crash_enabled", True)) and bool(
        getattr(guild_config, "anti_crash_log", True)
    )


def _event_description(event: str) -> str:
    traceback_text = traceback.format_exc(limit=4)
    return f"Evento: {event}\n```{truncate_text(traceback_text, 1500)}```"


async def _log_error(guild: discord.Guild, title: str, description: str, guild_config) -> None:
    if not _can_emit_error_log(guild):
        return
    if not _is_error_logging_enabled(guild_config):
        return
    channel = await ensure_log_channel(guild, LOGS_ERROS, guild_config=guild_config)
    if channel is None:
        return
    embed = discord.Embed(
        title=title,
        description=truncate_text(description, 2048),
        color=discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    await channel.send(embed=embed)


_ERROR_LOG_LAST_SENT: dict[int, float] = {}
_ERROR_LOG_COOLDOWN_SECONDS = 60


def _can_emit_error_log(guild: discord.Guild) -> bool:
    now = time.monotonic()
    last_sent = _ERROR_LOG_LAST_SENT.get(guild.id, 0.0)
    if now - last_sent < _ERROR_LOG_COOLDOWN_SECONDS:
        return False
    _ERROR_LOG_LAST_SENT[guild.id] = now
    return True
