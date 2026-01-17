import asyncio
import time

import discord

import config
from app.bot_instance import bot

_member_topic_last_update = {}
_member_topic_tasks = {}
_emoji_map_checked = False
_emoji_map_valid = True


def _validate_emoji_map() -> bool:
    mapping = config.MEMBER_TOPIC_DIGIT_EMOJI_IDS
    if not mapping:
        return False
    if any(d not in mapping for d in "0123456789"):
        return False
    values = list(mapping.values())
    if len(set(values)) != len(values):
        return False
    return True


def _format_member_count(count: int) -> str:
    global _emoji_map_checked, _emoji_map_valid
    text = str(count)
    if not config.MEMBER_TOPIC_USE_EMOJI:
        return text
    if not _emoji_map_checked:
        _emoji_map_valid = _validate_emoji_map()
        _emoji_map_checked = True
        if config.DEBUG and not _emoji_map_valid:
            print("Mapa de emojis invalido; usando numeros simples no assunto.")
    if not _emoji_map_valid:
        return text
    parts = []
    for ch in text:
        emoji_id = config.MEMBER_TOPIC_DIGIT_EMOJI_IDS.get(ch)
        if emoji_id:
            emoji = bot.get_emoji(int(emoji_id))
            if emoji:
                parts.append(str(emoji))
                continue
        parts.append(ch)
    return "".join(parts)


async def update_member_topic(guild: discord.Guild, force: bool = False):
    if not config.MEMBER_TOPIC_CHANNEL_ID:
        return
    channel = guild.get_channel(config.MEMBER_TOPIC_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        return
    now = time.monotonic()
    last = _member_topic_last_update.get(guild.id, 0.0)
    cooldown = max(0, config.MEMBER_TOPIC_COOLDOWN_SECONDS)
    if not force and cooldown and now - last < cooldown:
        remaining = cooldown - (now - last)
        task = _member_topic_tasks.get(guild.id)
        if task is None or task.done():
            _member_topic_tasks[guild.id] = asyncio.create_task(_delayed_member_topic_update(guild, remaining))
        return
    count = guild.member_count or 0
    count_text = _format_member_count(count)
    topic = config.MEMBER_TOPIC_TEMPLATE.format(count=count_text)
    try:
        if channel.topic != topic:
            await channel.edit(topic=topic, reason="Atualizar contador de membros")
        _member_topic_last_update[guild.id] = time.monotonic()
    except discord.Forbidden:
        return


async def _delayed_member_topic_update(guild: discord.Guild, delay: float):
    await asyncio.sleep(max(0.0, delay))
    await update_member_topic(guild, force=True)
