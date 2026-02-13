import logging
import time

import discord

from db import repositories
from app.discord_helpers import LOGS_TEMPO_CALL, ensure_log_channel
from app.voice.time_helpers import format_duration, is_voice_countable
from app.xp.manager import award_voice_xp
from db.repositories import get_guild_config

_voice_sessions: dict[tuple[int, int], float] = {}
logger = logging.getLogger("bot.voice.time")


async def _start_voice_session(guild_id: int, user_id: int, start: float) -> None:
    _voice_sessions[(guild_id, user_id)] = start
    await repositories.upsert_voice_session(guild_id, user_id, start)


async def reset_voice_tracking(member: discord.Member):
    guild_id = member.guild.id
    user_id = member.id
    if member.voice and is_voice_countable(member.voice):
        now = time.time()
        await _start_voice_session(guild_id, user_id, now)
        return
    _voice_sessions.pop((guild_id, user_id), None)
    await repositories.delete_voice_session(guild_id, user_id)


async def seed_voice_sessions(guilds: list[discord.Guild]) -> None:
    now = time.time()
    for guild in guilds:
        guild_id = guild.id
        existing = await repositories.get_voice_sessions(guild.id)
        active_ids = set()
        for channel in list(guild.voice_channels) + list(guild.stage_channels):
            for member in channel.members:
                if member.bot:
                    continue
                if not is_voice_countable(member.voice):
                    continue
                user_id = member.id
                start = existing.get(user_id, now)
                await _start_voice_session(guild_id, user_id, start)
                active_ids.add(member.id)
        for user_id in set(existing.keys()) - active_ids:
            await repositories.delete_voice_session(guild_id, user_id)


async def handle_voice_time_update(
    member: discord.Member, before: discord.VoiceState, after: discord.VoiceState, guild_config=None
):
    if member.bot:
        return

    guild_id = member.guild.id
    user_id = member.id
    key = (guild_id, user_id)
    now = time.time()

    before_countable = is_voice_countable(before)
    after_countable = is_voice_countable(after)

    if before.channel != after.channel:
        if before.channel and key in _voice_sessions:
            await _close_voice_session(member, key, now, guild_config)
        if after_countable:
            await _start_voice_session(guild_id, user_id, now)
        return

    if before_countable and not after_countable:
        await _close_voice_session(member, key, now, guild_config)
        return

    if after_countable and not before_countable:
        await _start_voice_session(guild_id, user_id, now)
        return

    if after_countable and key not in _voice_sessions:
        await _start_voice_session(guild_id, user_id, now)
        return


async def _close_voice_session(
    member: discord.Member, key: tuple[int, int], now: float, guild_config=None
):
    if guild_config is None:
        guild_config = await get_guild_config(member.guild.id)
    start = _voice_sessions.pop(key, None)
    if start is None:
        start = await repositories.get_voice_session(member.guild.id, member.id)
    await repositories.delete_voice_session(member.guild.id, member.id)
    if start is None:
        return
    duration = int(now - start)
    min_seconds = int(getattr(guild_config, "voice_call_min_seconds", 0) or 0)
    if duration < max(0, min_seconds):
        return

    prev_total = 0
    new_total = duration
    persist_ok = True
    try:
        prev_total = await repositories.get_voice_time_total(member.guild.id, member.id)
        new_total = prev_total + duration
        await repositories.add_voice_time(member.guild.id, member.id, duration)
        await award_voice_xp(member.guild.id, member.id, duration, guild_config)
    except Exception:
        persist_ok = False
        logger.exception(
            "voice_time.persist.failed guild_id=%s user_id=%s duration=%s",
            int(member.guild.id),
            int(member.id),
            int(duration),
        )

    channel = await ensure_log_channel(member.guild, LOGS_TEMPO_CALL, guild_config=guild_config)
    if channel is None:
        return

    session_text = format_duration(duration)
    total_text = format_duration(new_total)
    embed = discord.Embed(
        title="Tempo em call",
        color=discord.Color.blue(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=member.mention, inline=False)
    embed.add_field(name="Sessao:", value=session_text, inline=False)
    if persist_ok:
        embed.add_field(name="Total acumulado:", value=total_text, inline=False)
    else:
        embed.add_field(name="Total acumulado:", value=f"{total_text} (pendente)", inline=False)
    await channel.send(embed=embed)
