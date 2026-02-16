import logging

import discord

import config
from app.bot_instance import bot

logger = logging.getLogger("bot.events.member_topic")


def _validate_emoji_map(mapping: dict) -> bool:
    if not mapping:
        return False
    if any(d not in mapping for d in "0123456789"):
        return False
    values = list(mapping.values())
    if len(set(values)) != len(values):
        return False
    return True


def _resolve_emoji_mapping(guild_config) -> dict:
    mapping = getattr(guild_config, "member_topic_digit_emoji_ids", None)
    if not mapping:
        return getattr(config, "DEFAULT_MEMBER_TOPIC_DIGIT_EMOJI_IDS", {})
    return mapping


def format_member_count(count: int, guild_config) -> str:
    text = str(count)
    use_emoji = bool(getattr(guild_config, "member_topic_use_emoji", True))
    if not use_emoji:
        return text
    mapping = _resolve_emoji_mapping(guild_config)
    if not _validate_emoji_map(mapping):
        if config.DEBUG:
            logger.warning("member_topic.invalid_emoji_map_fallback")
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
