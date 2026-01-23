import discord


def is_voice_countable(state: discord.VoiceState | None) -> bool:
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
