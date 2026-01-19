import discord

from app.bot_instance import bot
from app.discord_helpers import apply_punishment_overwrites, get_cached_punishment_role
from app.utils import set_voice_mute
from app.voice.logs import log_voice_update
from app.voice.time import handle_voice_time_update
from db.repositories import get_guild_config


@bot.event
async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    guild_config = await get_guild_config(member.guild.id)
    await handle_voice_time_update(member, before, after, guild_config)
    if not after.channel:
        if before.channel:
            await log_voice_update(member, before, after, guild_config)
        return
    role_mutado = get_cached_punishment_role(member.guild, "mutado", guild_config=guild_config)
    role_castigo = get_cached_punishment_role(member.guild, "castigo", guild_config=guild_config)
    if (role_mutado and role_mutado in member.roles) or (role_castigo and role_castigo in member.roles):
        if after.mute:
            return
        await set_voice_mute(member, True)
    await log_voice_update(member, before, after, guild_config)


@bot.event
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    guild = channel.guild
    guild_config = await get_guild_config(guild.id)
    role_castigo = get_cached_punishment_role(guild, "castigo", guild_config=guild_config)
    role_mutado = get_cached_punishment_role(guild, "mutado", guild_config=guild_config)
    if role_castigo:
        await apply_punishment_overwrites(channel, role_castigo, "castigo")
    if role_mutado:
        await apply_punishment_overwrites(channel, role_mutado, "mutado")
