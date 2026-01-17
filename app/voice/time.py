import time

import discord

import config
from app import db
from app.discord_helpers import LOGS_TEMPO_CALL, ensure_log_channel

_voice_sessions: dict[tuple[int, int], float] = {}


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
                start = existing.get(member.id, now)
                _voice_sessions[(guild.id, member.id)] = start
                await db.upsert_voice_session(guild.id, member.id, start)
                active_ids.add(member.id)
        for user_id in set(existing.keys()) - active_ids:
            await db.delete_voice_session(guild.id, user_id)


async def handle_voice_time_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    if member.bot:
        return
    if before.channel == after.channel:
        return

    key = (member.guild.id, member.id)
    now = time.time()

    if after.channel and not before.channel:
        _voice_sessions[key] = now
        await db.upsert_voice_session(member.guild.id, member.id, now)
        return

    if before.channel and after.channel:
        if key not in _voice_sessions:
            _voice_sessions[key] = now
            await db.upsert_voice_session(member.guild.id, member.id, now)
        return

    if before.channel and not after.channel:
        start = _voice_sessions.pop(key, None)
        if start is None:
            start = await db.get_voice_session(member.guild.id, member.id)
        await db.delete_voice_session(member.guild.id, member.id)
        if start is None:
            return
        duration = int(now - start)
        if duration < max(0, config.VOICE_CALL_MIN_SECONDS):
            return

        prev_total = await db.get_voice_time_total(member.guild.id, member.id)
        new_total = prev_total + duration
        await db.add_voice_time(member.guild.id, member.id, duration)

        channel = await ensure_log_channel(member.guild, LOGS_TEMPO_CALL)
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
