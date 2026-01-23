import asyncio
import time

import discord

import config
from app.events.member_topic_helpers import format_member_count
from db.repositories import get_guild_config

_member_topic_last_update = {}
_member_topic_tasks = {}


async def update_member_topic(guild: discord.Guild, force: bool = False, guild_config=None):
    if guild_config is None:
        guild_config = await get_guild_config(guild.id)
    channel = _get_member_topic_channel(guild, guild_config)
    if channel is None:
        return
    now = time.monotonic()
    last = _member_topic_last_update.get(guild.id, 0.0)
    cooldown = max(0, int(getattr(guild_config, "member_topic_cooldown_seconds", 0) or 0))
    if not force and cooldown and now - last < cooldown:
        remaining = cooldown - (now - last)
        task = _member_topic_tasks.get(guild.id)
        if task is None or task.done():
            _member_topic_tasks[guild.id] = asyncio.create_task(_delayed_member_topic_update(guild, remaining))
        return
    count = guild.member_count or 0
    count_text = format_member_count(count, guild_config)
    topic = _render_member_topic(count_text, guild_config)
    try:
        if channel.topic != topic:
            await channel.edit(topic=topic, reason="Atualizar contador de membros")
        _member_topic_last_update[guild.id] = time.monotonic()
    except discord.Forbidden:
        return


def _get_member_topic_channel(
    guild: discord.Guild, guild_config
) -> discord.TextChannel | None:
    channel_id = int(getattr(guild_config, "member_topic_channel_id", 0) or 0)
    if not channel_id:
        return None
    channel = guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return None
    return channel


def _render_member_topic(count_text: str, guild_config) -> str:
    template = str(getattr(guild_config, "member_topic_template", "") or "").strip()
    if not template:
        template = str(getattr(config, "DEFAULT_MEMBER_TOPIC_TEMPLATE", "MEMBROS TDW: {count}") or "")
    return _safe_format_template(template, count_text)


def _safe_format_template(template: str, count_text: str) -> str:
    try:
        return template.format(count=count_text)
    except Exception:
        return f"MEMBROS TDW: {count_text}"


async def _delayed_member_topic_update(guild: discord.Guild, delay: float):
    await asyncio.sleep(max(0.0, delay))
    await update_member_topic(guild, force=True)
