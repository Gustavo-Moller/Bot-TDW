import time
import asyncio
from datetime import datetime, timezone
from functools import wraps
from typing import Set

import discord
from discord import app_commands

import config
from db.repositories import get_guild_config
from utils.permissions import (
    can_manage_channels as _can_manage_channels,
    can_manage_messages as _can_manage_messages,
    can_manage_roles as _can_manage_roles,
    can_use_ban_command as _can_use_ban_command,
    can_use_kick_command as _can_use_kick_command,
    can_use_mod_commands as _can_use_mod_commands,
    is_admin as _is_admin,
    module_enabled as _module_enabled,
)
from utils.timeparse import parse_duration_to_seconds


def user_tag(member: discord.Member) -> str:
    if member.discriminator and member.discriminator != "0":
        return f"{member.name}#{member.discriminator}"
    return member.name


def account_age_days(member: discord.Member) -> int:
    now = datetime.now(timezone.utc)
    return (now - member.created_at).days


def get_welcome_channel(guild: discord.Guild, guild_config=None):
    channel_id = 0
    if guild_config is not None:
        channel_id = int(getattr(guild_config, "welcome_channel_id", 0) or 0)
    else:
        channel_id = int(getattr(config, "DEFAULT_WELCOME_CHANNEL_ID", 0) or 0)
    if channel_id:
        channel = guild.get_channel(channel_id)
        if isinstance(channel, discord.TextChannel):
            return channel
    if guild.system_channel:
        return guild.system_channel
    for channel in guild.text_channels:
        perms = channel.permissions_for(guild.me)
        if perms.send_messages:
            return channel
    return None


def get_log_category(guild: discord.Guild, guild_config=None):
    category_id = 0
    if guild_config is not None:
        category_id = int(getattr(guild_config, "log_category_id", 0) or 0)
    else:
        category_id = int(getattr(config, "DEFAULT_LOG_CATEGORY_ID", 0) or 0)
    category = guild.get_channel(category_id) if category_id else None
    if isinstance(category, discord.CategoryChannel):
        return category
    return None


def get_inviter_text(inviter: discord.User | None):
    if inviter is None:
        return "Desconhecido"
    if isinstance(inviter, discord.Member):
        return f"{inviter.mention} ({user_tag(inviter)})"
    return inviter.mention


def is_admin(member: discord.Member, guild_config=None) -> bool:
    return _is_admin(member, guild_config)


def has_command_role(member: discord.Member, guild_config, command_name: str) -> bool:
    if not isinstance(member, discord.Member) or guild_config is None:
        return False
    mapping = getattr(guild_config, "command_role_ids", {}) or {}
    allowed = mapping.get(command_name, [])
    if not allowed:
        return False
    member_role_ids = {role.id for role in member.roles}
    return any(role_id in member_role_ids for role_id in allowed)


async def get_guild_config_for_interaction(interaction: discord.Interaction):
    if interaction.guild is None:
        return None
    return await get_guild_config(interaction.guild.id)


async def ensure_module_enabled(
    interaction: discord.Interaction, module_name: str, guild_config=None
) -> bool:
    if interaction.guild is None:
        return True
    if guild_config is None:
        guild_config = await get_guild_config(interaction.guild.id)
    if _module_enabled(guild_config, module_name):
        return True
    mark_skip_command_log(interaction)
    content = f"Modulo {module_name} desativado."
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True)
    else:
        await interaction.response.send_message(content, ephemeral=True)
    return False


def can_use_mod_commands(member: discord.Member, guild_config=None) -> bool:
    return _can_use_mod_commands(member, guild_config)


def can_use_ban_command(member: discord.Member, guild_config=None) -> bool:
    return _can_use_ban_command(member, guild_config)


def can_use_kick_command(member: discord.Member, guild_config=None) -> bool:
    return _can_use_kick_command(member, guild_config)


def can_manage_channels(member: discord.Member, guild_config=None) -> bool:
    return _can_manage_channels(member, guild_config)


def can_manage_roles(member: discord.Member, guild_config=None) -> bool:
    return _can_manage_roles(member, guild_config)


def can_manage_messages(member: discord.Member, guild_config=None) -> bool:
    return _can_manage_messages(member, guild_config)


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


_command_log_skip_ids: Set[int] = set()


def mark_skip_command_log(interaction: discord.Interaction) -> None:
    _command_log_skip_ids.add(int(interaction.id))


def should_skip_command_log(interaction: discord.Interaction) -> bool:
    interaction_id = int(interaction.id)
    if interaction_id in _command_log_skip_ids:
        _command_log_skip_ids.discard(interaction_id)
        return True
    return False


class CommandLogError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.log_message = message


def command_logger(command_name: str):
    def decorator(func):
        @wraps(func)
        async def wrapper(interaction: discord.Interaction, *args, **kwargs):
            start = time.perf_counter()
            try:
                result = await func(interaction, *args, **kwargs)
                if should_skip_command_log(interaction):
                    return result
                elapsed_ms = (time.perf_counter() - start) * 1000
                _log_command(interaction, command_name, elapsed_ms, None)
                return result
            except Exception as exc:
                if isinstance(exc, app_commands.CheckFailure):
                    raise
                elapsed_ms = (time.perf_counter() - start) * 1000
                if should_skip_command_log(interaction):
                    if isinstance(exc, CommandLogError):
                        return None
                    raise
                _log_command(interaction, command_name, elapsed_ms, exc)
                if isinstance(exc, CommandLogError):
                    return None
                raise

        return wrapper

    return decorator


def _log_command(interaction: discord.Interaction, command_name: str, elapsed_ms: float, exc: Exception | None):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    user = f"{interaction.user} ({interaction.user.id})" if interaction.user else "unknown"
    guild = str(interaction.guild.id) if interaction.guild else "DM"
    if exc is None:
        status = "ok"
    else:
        log_message = getattr(exc, "log_message", "")
        status = f"error={log_message}" if log_message else f"error={type(exc).__name__}"
    print(f"[{ts}] CMD {command_name} {status} user={user} guild={guild} ms={elapsed_ms:.1f}")
    if interaction.guild:
        asyncio.create_task(_safe_log_command_channel(interaction, command_name, exc))


def _format_command_value(interaction: discord.Interaction, option: dict) -> str:
    value = option.get("value")
    opt_type = option.get("type")
    if value is None:
        return "None"
    try:
        type_enum = discord.AppCommandOptionType(opt_type)
    except ValueError:
        type_enum = None
    if interaction.guild and type_enum:
        if type_enum == discord.AppCommandOptionType.user:
            member = interaction.guild.get_member(int(value))
            if member:
                return member.mention
        if type_enum == discord.AppCommandOptionType.role:
            role = interaction.guild.get_role(int(value))
            if role:
                return role.mention
        if type_enum == discord.AppCommandOptionType.channel:
            channel = interaction.guild.get_channel(int(value))
            if channel:
                return channel.mention
        if type_enum == discord.AppCommandOptionType.mentionable:
            member = interaction.guild.get_member(int(value))
            if member:
                return member.mention
            role = interaction.guild.get_role(int(value))
            if role:
                return role.mention
    if type_enum == discord.AppCommandOptionType.boolean:
        return "true" if value else "false"
    return str(value)


def _format_command_text(interaction: discord.Interaction, command_name: str) -> str:
    base_name = f"/{command_name}"
    data = interaction.data or {}
    options = data.get("options", [])
    parts = [base_name]

    def walk(opts):
        for opt in opts:
            opt_type = opt.get("type")
            if opt_type in (1, 2):  # subcommand or subcommand_group
                parts.append(opt.get("name", ""))
                walk(opt.get("options", []))
            else:
                name = opt.get("name", "arg")
                value = _format_command_value(interaction, opt)
                parts.append(f"{name}:{value}")

    walk(options)
    return " ".join(filter(None, parts))


async def _log_command_channel(
    interaction: discord.Interaction, command_name: str, exc: Exception | None
) -> None:
    from app.discord_helpers import LOGS_COMANDOS, ensure_log_channel

    if interaction.guild is None:
        return
    guild_config = await get_guild_config(interaction.guild.id)
    channel = await ensure_log_channel(interaction.guild, LOGS_COMANDOS, guild_config=guild_config)
    if channel is None:
        return
    user = interaction.user.mention if interaction.user else "unknown"
    channel_text = interaction.channel.mention if interaction.channel else "DM"
    command_text = _format_command_text(interaction, command_name)
    if exc is None:
        status = "OK"
        color = discord.Color.blue()
    else:
        log_message = getattr(exc, "log_message", "")
        status = f"Erro: {log_message}" if log_message else f"Erro: {type(exc).__name__}"
        color = discord.Color.red()
    embed = discord.Embed(
        title="<:cmd:1414310312546406531> Comando utilizado",
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=user, inline=False)
    embed.add_field(name="Canal:", value=channel_text, inline=False)
    embed.add_field(name="Comando:", value=command_text, inline=False)
    embed.add_field(name="Status:", value=status, inline=False)
    await channel.send(embed=embed)


async def _safe_log_command_channel(
    interaction: discord.Interaction, command_name: str, exc: Exception | None
) -> None:
    try:
        await _log_command_channel(interaction, command_name, exc)
    except Exception:
        return
