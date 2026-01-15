import time
from datetime import datetime, timezone
from functools import wraps

import discord

import config


def user_tag(member: discord.Member) -> str:
    if member.discriminator and member.discriminator != "0":
        return f"{member.name}#{member.discriminator}"
    return member.name


def account_age_days(member: discord.Member) -> int:
    now = datetime.now(timezone.utc)
    return (now - member.created_at).days


def parse_duration_to_seconds(value: str | None):
    if not value:
        return None
    value = value.strip().lower()
    if not value:
        return None
    unit = value[-1]
    number_part = value[:-1] if unit.isalpha() else value
    if unit.isalpha() and unit not in {"s", "m", "h", "d"}:
        return None
    try:
        amount = int(number_part)
    except ValueError:
        return None
    if amount <= 0:
        return None
    multiplier = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return amount * multiplier.get(unit, 1)


def get_welcome_channel(guild: discord.Guild):
    if config.WELCOME_CHANNEL_ID:
        channel = guild.get_channel(config.WELCOME_CHANNEL_ID)
        if isinstance(channel, discord.TextChannel):
            return channel
    if guild.system_channel:
        return guild.system_channel
    for channel in guild.text_channels:
        perms = channel.permissions_for(guild.me)
        if perms.send_messages:
            return channel
    return None


def get_log_category(guild: discord.Guild):
    category = guild.get_channel(config.LOG_CATEGORY_ID)
    if isinstance(category, discord.CategoryChannel):
        return category
    return None


def get_inviter_text(inviter: discord.User | None):
    if inviter is None:
        return "Desconhecido"
    if isinstance(inviter, discord.Member):
        return f"{inviter.mention} ({user_tag(inviter)})"
    return inviter.mention


def can_use_mod_commands(member: discord.Member) -> bool:
    perms = member.guild_permissions
    return perms.administrator or perms.moderate_members


def can_use_ban_command(member: discord.Member) -> bool:
    perms = member.guild_permissions
    return perms.administrator or perms.ban_members


def hierarchy_blocked(actor: discord.Member, target: discord.Member, bot_member: discord.Member):
    if target.guild_permissions.administrator:
        return True
    if target.top_role >= bot_member.top_role:
        return True
    if actor.guild.owner_id == actor.id:
        return False
    return target.top_role >= actor.top_role


async def set_voice_mute(member: discord.Member, muted: bool):
    if member.voice and member.voice.mute == muted:
        return
    try:
        await member.edit(mute=muted, reason="Punicao de voz")
    except (discord.Forbidden, discord.HTTPException):
        pass


async def safe_defer(interaction: discord.Interaction):
    if interaction.response.is_done():
        return False
    try:
        await interaction.response.defer()
        return True
    except (discord.NotFound, discord.HTTPException):
        return False


def format_roles(roles: list[discord.Role]) -> str:
    if not roles:
        return "Nenhum"
    visible = [role.mention for role in roles if not role.is_default()]
    return " ".join(visible) if visible else "Nenhum"


def command_logger(command_name: str):
    def decorator(func):
        @wraps(func)
        async def wrapper(interaction: discord.Interaction, *args, **kwargs):
            start = time.perf_counter()
            try:
                result = await func(interaction, *args, **kwargs)
                elapsed_ms = (time.perf_counter() - start) * 1000
                _log_command(interaction, command_name, elapsed_ms, None)
                return result
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - start) * 1000
                _log_command(interaction, command_name, elapsed_ms, exc)
                raise

        return wrapper

    return decorator


def _log_command(interaction: discord.Interaction, command_name: str, elapsed_ms: float, exc: Exception | None):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    user = f"{interaction.user} ({interaction.user.id})" if interaction.user else "unknown"
    guild = str(interaction.guild.id) if interaction.guild else "DM"
    status = "ok" if exc is None else f"error={type(exc).__name__}"
    print(f"[{ts}] CMD {command_name} {status} user={user} guild={guild} ms={elapsed_ms:.1f}")
