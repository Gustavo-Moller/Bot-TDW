def xp_for_level(level: int) -> int:
    safe_level = max(0, int(level))
    return 100 * safe_level * safe_level


def level_from_xp(total_xp: int) -> int:
    xp = max(0, int(total_xp))
    level = 0
    while xp_for_level(level + 1) <= xp:
        level += 1
    return level


def xp_progress(total_xp: int) -> tuple[int, int, int]:
    level = level_from_xp(total_xp)
    current_level_xp = xp_for_level(level)
    next_level_xp = xp_for_level(level + 1)
    return level, current_level_xp, next_level_xp
