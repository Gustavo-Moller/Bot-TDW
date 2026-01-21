import time

import discord

from app import db
from app.discord_helpers import LOGS_TEMPO_CALL, ensure_log_channel
from db.repositories import get_guild_config

_voice_sessions: dict[tuple[int, int], float] = {}


def _is_countable(state: discord.VoiceState | None) -> bool:
    if state is None or state.channel is None:
        return False
    return not state.self_deaf and not state.deaf


def format_duration(total_seconds: int) -> str:
    seconds = max(0, int(total_seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes or hours:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


async def seed_voice_sessions(guilds: list[discord.Guild]) -> None:
    now = time.time()
    for guild in guilds:
        existing = await db.get_voice_sessions(guild.id)
        active_ids = set()
        for channel in list(guild.voice_channels) + list(guild.stage_channels):
            for member in channel.members:
                if member.bot:
                    continue
                if not _is_countable(member.voice):
                    continue
                start = existing.get(member.id, now)
                _voice_sessions[(guild.id, member.id)] = start
                await db.upsert_voice_session(guild.id, member.id, start)
                active_ids.add(member.id)
        for user_id in set(existing.keys()) - active_ids:
            await db.delete_voice_session(guild.id, user_id)


async def handle_voice_time_update(
    member: discord.Member, before: discord.VoiceState, after: discord.VoiceState, guild_config=None
):
    if member.bot:
        return

    key = (member.guild.id, member.id)
    now = time.time()

    before_countable = _is_countable(before)
    after_countable = _is_countable(after)

    if before.channel != after.channel:
        if before.channel and key in _voice_sessions:
            await _close_voice_session(member, key, now, guild_config)
        if after_countable:
            _voice_sessions[key] = now
            await db.upsert_voice_session(member.guild.id, member.id, now)
        return

    if before_countable and not after_countable:
        await _close_voice_session(member, key, now, guild_config)
        return

    if after_countable and not before_countable:
        _voice_sessions[key] = now
        await db.upsert_voice_session(member.guild.id, member.id, now)
        return

    if after_countable and key not in _voice_sessions:
        _voice_sessions[key] = now
        await db.upsert_voice_session(member.guild.id, member.id, now)
        return


async def _close_voice_session(
    member: discord.Member, key: tuple[int, int], now: float, guild_config=None
):
    if guild_config is None:
        guild_config = await get_guild_config(member.guild.id)
    start = _voice_sessions.pop(key, None)
    if start is None:
        start = await db.get_voice_session(member.guild.id, member.id)
    await db.delete_voice_session(member.guild.id, member.id)
    if start is None:
        return
    duration = int(now - start)
    min_seconds = int(getattr(guild_config, "voice_call_min_seconds", 0) or 0)
    if duration < max(0, min_seconds):
        return

    prev_total = await db.get_voice_time_total(member.guild.id, member.id)
    new_total = prev_total + duration
    await db.add_voice_time(member.guild.id, member.id, duration)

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
    embed.add_field(name="Total acumulado:", value=total_text, inline=False)
    await channel.send(embed=embed)
