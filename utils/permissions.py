import discord

from db.models import GuildConfig


def is_config_admin(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if guild_config is None or not isinstance(member, discord.Member):
        return False
    if member.guild and member.guild.owner_id == member.id:
        return True
    if member.id in guild_config.admin_user_ids:
        return True
    role_ids = {role.id for role in member.roles}
    return any(role_id in role_ids for role_id in guild_config.admin_role_ids)


def is_admin(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    return perms.administrator or is_config_admin(member, guild_config)


def can_use_mod_commands(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.moderate_members


def can_use_ban_command(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.ban_members


def can_use_kick_command(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.kick_members


def can_manage_channels(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.manage_channels


def can_manage_roles(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.manage_roles


def can_manage_messages(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.manage_messages


def module_enabled(guild_config: GuildConfig | None, module_name: str) -> bool:
    if guild_config is None:
        return True
    return module_name in guild_config.enabled_modules
