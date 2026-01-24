import discord
from discord.ext import commands

INTENTS = discord.Intents.default()
INTENTS.guilds = True
INTENTS.members = True
INTENTS.emojis_and_stickers = True
INTENTS.message_content = True
INTENTS.voice_states = True

bot = commands.Bot(command_prefix=["!", "t-"], intents=INTENTS)
