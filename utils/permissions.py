"""
Utilitários de permissão para verificar acessos e roles.

Verifica se um membro tem permissão para usar comandos e gerenciar recursos.
"""

import discord
from db.models import GuildConfig
from utils.logger import get_logger

logger = get_logger(__name__)


# ============================================================================
# Admin Checks
# ============================================================================

def is_config_admin(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se o membro é admin conforme configuração da guild.
    
    O membro é admin se:
    - É dono do servidor, OU
    - Tem um cargo na lista admin_role_ids da guild_config
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild (pode ser None).
    
    Returns:
        True se é admin, False caso contrário.
    """
    if guild_config is None or not isinstance(member, discord.Member):
        return False
    
    # Dona do servidor é sempre admin
    if member.guild and member.guild.owner_id == member.id:
        return True
    
    # Verificar cargos admin
    member_role_ids = {role.id for role in member.roles}
    return any(role_id in member_role_ids for role_id in guild_config.admin_role_ids)


def is_admin(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se o membro é admin (permissão Discord ou configuração).
    
    Admin se:
    - Tem permissão de Administrator no Discord, OU
    - É admin conforme is_config_admin()
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild.
    
    Returns:
        True se é admin, False caso contrário.
    """
    if not isinstance(member, discord.Member):
        return False
    
    perms = member.guild_permissions
    return perms.administrator or is_config_admin(member, guild_config)


# ============================================================================
# Moderation Checks
# ============================================================================

def can_use_mod_commands(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se pode usar comandos de moderação (timeout, avisos, etc).
    
    Pode usar se:
    - É admin, OU
    - Tem permissão moderate_members
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild.
    
    Returns:
        True se pode usar, False caso contrário.
    """
    if not isinstance(member, discord.Member):
        return False
    
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.moderate_members


def can_use_ban_command(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se pode banir membros.
    
    Pode banir se:
    - É admin, OU
    - Tem permissão ban_members
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild.
    
    Returns:
        True se pode banir, False caso contrário.
    """
    if not isinstance(member, discord.Member):
        return False
    
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.ban_members


def can_use_kick_command(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se pode expulsar membros.
    
    Pode expulsar se:
    - É admin, OU
    - Tem permissão kick_members
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild.
    
    Returns:
        True se pode expulsar, False caso contrário.
    """
    if not isinstance(member, discord.Member):
        return False
    
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.kick_members


# ============================================================================
# Management Checks
# ============================================================================

def can_manage_channels(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se pode gerenciar canais.
    
    Pode gerenciar se:
    - É admin, OU
    - Tem permissão manage_channels
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild.
    
    Returns:
        True se pode gerenciar, False caso contrário.
    """
    if not isinstance(member, discord.Member):
        return False
    
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.manage_channels


def can_manage_roles(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se pode gerenciar cargos.
    
    Pode gerenciar se:
    - É admin, OU
    - Tem permissão manage_roles
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild.
    
    Returns:
        True se pode gerenciar, False caso contrário.
    """
    if not isinstance(member, discord.Member):
        return False
    
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.manage_roles


def can_manage_messages(member: discord.Member, guild_config: GuildConfig | None) -> bool:
    """
    Verifica se pode gerenciar mensagens (deletar/limpar).
    
    Pode gerenciar se:
    - É admin, OU
    - Tem permissão manage_messages
    
    Args:
        member: Membro a verificar.
        guild_config: Configuração da guild.
    
    Returns:
        True se pode gerenciar, False caso contrário.
    """
    if not isinstance(member, discord.Member):
        return False
    
    perms = member.guild_permissions
    return is_admin(member, guild_config) or perms.manage_messages


# ============================================================================
# Module Checks
# ============================================================================

def module_enabled(guild_config: GuildConfig | None, module_name: str) -> bool:
    """
    Verifica se um módulo está habilitado para a guild.
    
    Se guild_config for None, o módulo é considerado habilitado por padrão.
    
    Args:
        guild_config: Configuração da guild (pode ser None).
        module_name: Nome do módulo (ex: "moderation", "logs", "welcome").
    
    Returns:
        True se o módulo está habilitado, False caso contrário.
    """
    if guild_config is None:
        return True
    return module_name in guild_config.enabled_modules
