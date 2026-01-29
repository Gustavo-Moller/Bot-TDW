import discord
from discord.ext import commands

import config
from db.repositories import get_guild_config

INTENTS = discord.Intents.default()
INTENTS.guilds = True
INTENTS.members = True
INTENTS.emojis_and_stickers = True
INTENTS.message_content = True
INTENTS.voice_states = True

async def _resolve_prefix(bot: commands.Bot, message: discord.Message):
    prefix = str(getattr(config, "DEFAULT_PREFIX", "!") or "!").strip()
    if message.guild:
        guild_config = await get_guild_config(message.guild.id)
        if guild_config and str(guild_config.prefix or "").strip():
            prefix = str(guild_config.prefix).strip()
    return [prefix]


bot = commands.Bot(command_prefix=_resolve_prefix, intents=INTENTS, help_command=None)
