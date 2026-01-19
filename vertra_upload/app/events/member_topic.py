import asyncio
import time

import discord

import config
from app.bot_instance import bot
from db.repositories import get_guild_config

_member_topic_last_update = {}
_member_topic_tasks = {}


def _validate_emoji_map(mapping: dict) -> bool:
    if not mapping:
        return False
    if any(d not in mapping for d in "0123456789"):
        return False
    values = list(mapping.values())
    if len(set(values)) != len(values):
        return False
    return True


def _format_member_count(count: int, guild_config) -> str:
    text = str(count)
    use_emoji = bool(getattr(guild_config, "member_topic_use_emoji", True))
    if not use_emoji:
        return text
    mapping = getattr(guild_config, "member_topic_digit_emoji_ids", None)
    if not mapping:
        mapping = getattr(config, "DEFAULT_MEMBER_TOPIC_DIGIT_EMOJI_IDS", {})
    if not _validate_emoji_map(mapping):
        if config.DEBUG:
            print("Mapa de emojis invalido; usando numeros simples no assunto.")
        return text
    parts = []
    for ch in text:
        emoji_id = mapping.get(ch)
        if emoji_id:
            emoji = bot.get_emoji(int(emoji_id))
            if emoji:
                parts.append(str(emoji))
                continue
        parts.append(ch)
    return "".join(parts)


async def update_member_topic(guild: discord.Guild, force: bool = False, guild_config=None):
    if guild_config is None:
        guild_config = await get_guild_config(guild.id)
    channel_id = int(getattr(guild_config, "member_topic_channel_id", 0) or 0)
    if not channel_id:
        return
    channel = guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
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
    count_text = _format_member_count(count, guild_config)
    template = str(getattr(guild_config, "member_topic_template", "") or "").strip()
    if not template:
        template = str(getattr(config, "DEFAULT_MEMBER_TOPIC_TEMPLATE", "MEMBROS TDW: {count}") or "")
    try:
        topic = template.format(count=count_text)
    except Exception:
        topic = f"MEMBROS TDW: {count_text}"
    try:
        if channel.topic != topic:
            await channel.edit(topic=topic, reason="Atualizar contador de membros")
        _member_topic_last_update[guild.id] = time.monotonic()
    except discord.Forbidden:
        return


async def _delayed_member_topic_update(guild: discord.Guild, delay: float):
    await asyncio.sleep(max(0.0, delay))
    await update_member_topic(guild, force=True)
