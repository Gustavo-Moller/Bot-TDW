import time

import config
from db import repositories

_MESSAGE_COOLDOWN: dict[tuple[int, int], float] = {}
_MESSAGE_COUNTS: dict[tuple[int, int], int] = {}


def _get_config_int(guild_config, name: str, default: int) -> int:
    value = getattr(guild_config, name, None)
    if value is None:
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def _xp_enabled(guild_config) -> bool:
    return bool(getattr(guild_config, "xp_enabled", config.DEFAULT_XP_ENABLED))


def _cooldown_ready(cache: dict[tuple[int, int], float], key: tuple[int, int], seconds: int) -> bool:
    if seconds <= 0:
        return True
    now = time.monotonic()
    ready_at = cache.get(key, 0.0)
    if now < ready_at:
        return False
    cache[key] = now + seconds
    return True


async def award_message_xp(guild_id: int, user_id: int, guild_config) -> int:
    if not _xp_enabled(guild_config):
        return 0
    per_message_points = _get_config_int(
        guild_config, "xp_message_points", config.DEFAULT_XP_MESSAGE_POINTS
    )
    batch_size = _get_config_int(
        guild_config,
        "xp_message_batch_size",
        config.DEFAULT_XP_MESSAGE_BATCH_SIZE,
    )
    batch_points = _get_config_int(
        guild_config,
        "xp_message_batch_points",
        config.DEFAULT_XP_MESSAGE_BATCH_POINTS,
    )
    cooldown = _get_config_int(
        guild_config,
        "xp_message_cooldown_seconds",
        config.DEFAULT_XP_MESSAGE_COOLDOWN_SECONDS,
    )
    awarded = 0
    if per_message_points > 0:
        if _cooldown_ready(_MESSAGE_COOLDOWN, (guild_id, user_id), cooldown):
            await repositories.add_xp(guild_id, user_id, per_message_points)
            awarded += per_message_points
    if batch_size > 0 and batch_points > 0:
        key = (guild_id, user_id)
        _MESSAGE_COUNTS[key] = _MESSAGE_COUNTS.get(key, 0) + 1
        while _MESSAGE_COUNTS[key] >= batch_size:
            if not _cooldown_ready(_MESSAGE_COOLDOWN, (guild_id, user_id), cooldown):
                break
            _MESSAGE_COUNTS[key] -= batch_size
            await repositories.add_xp(guild_id, user_id, batch_points)
            awarded += batch_points
    return awarded


async def award_voice_xp(
    guild_id: int, user_id: int, duration_seconds: int, guild_config
) -> int:
    if not _xp_enabled(guild_config):
        return 0
    points_per_hour = _get_config_int(
        guild_config,
        "xp_voice_points_per_hour",
        config.DEFAULT_XP_VOICE_POINTS_PER_HOUR,
    )
    if points_per_hour <= 0:
        return 0
    hours = int(max(0, duration_seconds) // 3600)
    if hours <= 0:
        return 0
    points = hours * points_per_hour
    await repositories.add_xp(guild_id, user_id, points)
    return points
