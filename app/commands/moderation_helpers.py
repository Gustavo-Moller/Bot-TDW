"""
Moderation Helpers

Utilities for moderation commands (ban, kick, mute, etc).
Includes permission validation, role management, and embed builders.
"""

from typing import Optional, Tuple

import discord
from discord import app_commands

import config
from app.utils import (
    can_manage_channels,
    can_manage_roles,
    can_use_ban_command,
    can_use_kick_command,
    can_use_mod_commands,
    has_command_role,
    hierarchy_blocked,
    mark_skip_command_log,
)
from db.models import GuildConfig

CASTIGO_ROLE_FALLBACK = "Castigo"
MUTED_ROLE_FALLBACK = "mutadokkkj"


async def send_ephemeral(interaction: discord.Interaction, content: str) -> None:
    """Send ephemeral error message, skipping command logging.
    
    Args:
        interaction: Discord interaction.
        content: Message text.
    """
    mark_skip_command_log(interaction)
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True)
    else:
        await interaction.response.send_message(content, ephemeral=True)


async def send_ephemeral_embed(interaction: discord.Interaction, embed: discord.Embed) -> None:
    """Send ephemeral embed message.
    
    Args:
        interaction: Discord interaction.
        embed: Discord embed object.
    """
    if interaction.response.is_done():
        await interaction.followup.send(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, ephemeral=True)


def _user_has_command_access(user: discord.Member, guild_config, command_name: str) -> bool:
    if has_command_role(user, guild_config, command_name):
        return True
    if command_name == "unlock":
        return has_command_role(user, guild_config, "unlok")
    return False


def build_embed(title: str, color: discord.Color, fields: list[tuple[str, str]]) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    for name, value in fields:
        embed.add_field(name=name, value=value, inline=False)
    return embed


def get_embed_color(guild_config: Optional[GuildConfig] = None) -> discord.Color:
    """Retorna a cor padrão de embed configurada para a guild.

    Args:
        guild_config: Configuração da guild. Se None, usa o fallback do config.

    Returns:
        discord.Color com a cor configurada.
    """
    hex_color = "#5865f2"
    if guild_config is not None:
        hex_color = getattr(guild_config, "default_embed_color", hex_color) or hex_color
    try:
        return discord.Color(int(hex_color.lstrip("#"), 16))
    except (ValueError, AttributeError):
        return discord.Color(0x5865F2)


def get_muted_role_id(guild_config) -> int:
    if guild_config is not None:
        role_id = int(getattr(guild_config, "muted_role_id", 0) or 0)
        if role_id:
            return role_id
    return int(getattr(config, "DEFAULT_MUTED_ROLE_ID", 0) or 0)


def get_castigo_role_id(guild_config) -> int:
    if guild_config is not None:
        role_id = int(getattr(guild_config, "castigo_role_id", 0) or 0)
        if role_id:
            return role_id
    return int(getattr(config, "DEFAULT_CASTIGO_ROLE_ID", 0) or 0)


def get_clear_settings(guild_config) -> tuple[int, int, int]:
    default_limit = int(getattr(config, "DEFAULT_CLEAR_PURGE_LIMIT", 0) or 0)
    default_batch_size = int(getattr(config, "DEFAULT_CLEAR_PURGE_BATCH_SIZE", 30) or 30)
    default_delay = int(getattr(config, "DEFAULT_CLEAR_PURGE_BATCH_DELAY_SECONDS", 2) or 2)
    limit = int(getattr(guild_config, "clear_purge_limit", default_limit) or default_limit)
    batch_size = int(getattr(guild_config, "clear_purge_batch_size", default_batch_size) or default_batch_size)
    delay_seconds = int(
        getattr(guild_config, "clear_purge_batch_delay_seconds", default_delay) or default_delay
    )
    return max(0, limit), max(1, batch_size), max(0, delay_seconds)


async def ensure_mod_access(
    interaction: discord.Interaction, target: discord.Member, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (_user_has_command_access(interaction.user, guild_config, command_name)
            or can_use_mod_commands(interaction.user, guild_config)):
        await send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await send_ephemeral(interaction, "Nao posso mutar este usuario.")
        return False
    return True


async def ensure_ban_access(
    interaction: discord.Interaction, target: discord.Member, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (_user_has_command_access(interaction.user, guild_config, command_name)
            or can_use_ban_command(interaction.user, guild_config)):
        await send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await send_ephemeral(interaction, "Nao posso banir este usuario.")
        return False
    return True


async def ensure_kick_access(
    interaction: discord.Interaction, target: discord.Member, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (_user_has_command_access(interaction.user, guild_config, command_name)
            or can_use_kick_command(interaction.user, guild_config)):
        await send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if hierarchy_blocked(interaction.user, target, bot_member):
        await send_ephemeral(interaction, "Nao posso expulsar este usuario.")
        return False
    return True


async def ensure_unban_access(interaction: discord.Interaction, guild_config) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (_user_has_command_access(interaction.user, guild_config, command_name)
            or can_use_ban_command(interaction.user, guild_config)):
        await send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    return True


async def ensure_lock_access(interaction: discord.Interaction, guild_config) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (_user_has_command_access(interaction.user, guild_config, command_name)
            or can_manage_channels(interaction.user, guild_config)):
        await send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    return True


async def ensure_role_access(
    interaction: discord.Interaction, target: discord.Member, role: discord.Role, guild_config
) -> bool:
    command_name = getattr(interaction.command, "name", "")
    if not (_user_has_command_access(interaction.user, guild_config, command_name)
            or can_manage_roles(interaction.user, guild_config)):
        await send_ephemeral(interaction, "Sem permissao para usar este comando.")
        return False
    bot_member = interaction.guild.me
    if not bot_member or not bot_member.guild_permissions.manage_roles:
        await send_ephemeral(interaction, "Bot sem permissao para gerenciar cargos.")
        return False
    if interaction.guild.owner_id != interaction.user.id and target.id == interaction.guild.owner_id:
        await send_ephemeral(interaction, "Nao posso alterar cargos do dono do servidor.")
        return False
    if hierarchy_blocked(interaction.user, target, bot_member):
        await send_ephemeral(interaction, "Nao posso alterar cargos deste usuario.")
        return False
    if role.is_default():
        await send_ephemeral(interaction, "Cargo invalido.")
        return False
    if role.managed:
        await send_ephemeral(interaction, "Nao posso alterar cargos gerenciados.")
        return False
    if role >= bot_member.top_role:
        await send_ephemeral(interaction, "Meu cargo precisa estar acima desse cargo.")
        return False
    if interaction.guild.owner_id != interaction.user.id and role >= interaction.user.top_role:
        await send_ephemeral(interaction, "Seu cargo precisa estar acima desse cargo.")
        return False
    return True


def get_option_value(interaction: discord.Interaction, name: str):
    data = interaction.data or {}
    options = data.get("options", [])
    if options and isinstance(options[0], dict) and "options" in options[0]:
        options = options[0].get("options", [])
    for option in options:
        if option.get("name") == name:
            return option.get("value")
    return None


def get_autocomplete_member(interaction: discord.Interaction) -> discord.Member | None:
    if interaction.guild is None:
        return None
    raw = get_option_value(interaction, "usuario")
    try:
        member_id = int(raw)
    except (TypeError, ValueError):
        return None
    return interaction.guild.get_member(member_id)


def iter_manageable_roles(interaction: discord.Interaction) -> list[discord.Role]:
    if interaction.guild is None:
        return []
    roles = [role for role in interaction.guild.roles if not role.is_default() and not role.managed]
    bot_member = interaction.guild.me
    if bot_member:
        roles = [role for role in roles if role < bot_member.top_role]
    if isinstance(interaction.user, discord.Member) and interaction.guild.owner_id != interaction.user.id:
        roles = [role for role in roles if role < interaction.user.top_role]
    return sorted(roles, key=lambda r: r.position, reverse=True)


def build_role_choices(roles: list[discord.Role], current: str):
    current = (current or "").lower().strip()
    choices = []
    for role in roles:
        if current and current not in role.name.lower():
            continue
        choices.append(app_commands.Choice(name=role.name, value=str(role.id)))
        if len(choices) >= 25:
            break
    return choices


async def autocomplete_addcargo(interaction: discord.Interaction, current: str):
    roles = iter_manageable_roles(interaction)
    member = get_autocomplete_member(interaction)
    if member:
        roles = [role for role in roles if role not in member.roles]
    return build_role_choices(roles, current)


async def autocomplete_removercargo(interaction: discord.Interaction, current: str):
    roles = iter_manageable_roles(interaction)
    member = get_autocomplete_member(interaction)
    if member:
        roles = [role for role in roles if role in member.roles]
    return build_role_choices(roles, current)


def resolve_role(guild: discord.Guild, value: str) -> discord.Role | None:
    raw = (value or "").strip()
    if raw.startswith("<@&") and raw.endswith(">"):
        raw = raw[3:-1]
    if raw.isdigit():
        role = guild.get_role(int(raw))
        if role:
            return role
    role = discord.utils.get(guild.roles, name=raw)
    if role:
        return role
    raw_lower = raw.lower()
    for role in guild.roles:
        if role.name.lower() == raw_lower:
            return role
    return None


def get_voice_channel(
    interaction: discord.Interaction, canal: discord.VoiceChannel | discord.StageChannel | None
):
    if canal is not None:
        return canal
    member = interaction.user
    if isinstance(member, discord.Member) and member.voice and member.voice.channel:
        if isinstance(member.voice.channel, (discord.VoiceChannel, discord.StageChannel)):
            return member.voice.channel
    return None
