"""
Utilitários para aplicação do bot Discord.

Funções auxiliares para gerenciar canais, configurações, permissões e logging de comandos.
"""

import time
import asyncio
from datetime import datetime, timezone
from functools import wraps
from typing import Set

import discord
from discord import app_commands

import config
from db.repositories import get_guild_config
from db.models import GuildConfig
from utils import permissions
from utils.logger import get_logger

logger = get_logger(__name__)


# ============================================================================
# User & Member Helpers
# ============================================================================

def user_tag(member: discord.Member) -> str:
    """
    Retorna a tag do usuário (nome#discriminador).
    
    Args:
        member: Membro do Discord.
    
    Returns:
        Tag do usuário ou apenas nome se sem discriminador.
    
    Example:
        >>> user_tag(member)
        'user#0001'
    """
    if member.discriminator and member.discriminator != "0":
        return f"{member.name}#{member.discriminator}"
    return member.name


def account_age_days(member: discord.Member) -> int:
    """
    Calcula idade da conta em dias.
    
    Args:
        member: Membro do Discord.
    
    Returns:
        Idade da conta em dias.
    """
    now = datetime.now(timezone.utc)
    return (now - member.created_at).days


def get_inviter_text(inviter: discord.User | None) -> str:
    """
    Formata texto do convitador.
    
    Args:
        inviter: Usuário que enviou convite (None se desconhecido).
    
    Returns:
        Texto formatado do convitador.
    
    Example:
        >>> get_inviter_text(User#0001)
        '@User (User#0001)'
    """
    if inviter is None:
        return "Desconhecido"
    if isinstance(inviter, discord.Member):
        return f"{inviter.mention} ({user_tag(inviter)})"
    return inviter.mention


# ============================================================================
# Guild Configuration Helpers
# ============================================================================

def _get_config_id(
    guild_config: GuildConfig | None,
    config_attr: str,
    default_attr: str
) -> int:
    """
    Resolve ID de configuração de guild ou global.
    
    Prioridade:
    1. Valor da guild_config se existir
    2. Valor padrão global de config
    
    Args:
        guild_config: Configuração específica da guild.
        config_attr: Nome do atributo em guild_config.
        default_attr: Nome do atributo padrão em config module.
    
    Returns:
        ID inteiro resolvido.
    """
    if guild_config is not None:
        value = int(getattr(guild_config, config_attr, 0) or 0)
        if value > 0:
            return value
    return int(getattr(config, default_attr, 0) or 0)


async def get_guild_config_for_interaction(interaction: discord.Interaction) -> GuildConfig | None:
    """
    Busca configuração da guild para uma interaction.
    
    Args:
        interaction: Interaction do Discord.
    
    Returns:
        Configuração da guild ou None se DM/erro.
    """
    if interaction.guild is None:
        return None
    return await get_guild_config(interaction.guild.id)


def get_welcome_channel(
    guild: discord.Guild,
    guild_config: GuildConfig | None = None
) -> discord.TextChannel | None:
    """
    Encontra canal de boas-vindas apropriado.
    
    Busca por prioridade:
    1. Channel ID configurado na guild_config
    2. Channel ID padrão global
    3. System channel (se bot tem permissão)
    4. Primeiro canal de texto onde bot pode enviar
    
    Args:
        guild: Guild para buscar canal.
        guild_config: Configuração da guild (opcional).
    
    Returns:
        TextChannel ou None se nenhum encontrado.
    """
    channel_id = _get_config_id(guild_config, "welcome_channel_id", "DEFAULT_WELCOME_CHANNEL_ID")
    bot_member = guild.me
    
    # Tentar usar channel ID específico
    if channel_id:
        channel = guild.get_channel(channel_id)
        if isinstance(channel, discord.TextChannel):
            return channel
    
    # Tentar system channel
    if guild.system_channel:
        if bot_member is None:
            return guild.system_channel
        perms = guild.system_channel.permissions_for(bot_member)
        if perms.send_messages:
            return guild.system_channel
    
    # Fallback: primeiro canal onde bot pode enviar
    if bot_member is None:
        # Se bot não está na guild, tentar retornar qualquer canal
        if guild.text_channels:
            return guild.text_channels[0]
        return None
    
    for channel in guild.text_channels:
        perms = channel.permissions_for(bot_member)
        if perms.send_messages:
            return channel
    
    return None


def get_log_category(
    guild: discord.Guild,
    guild_config: GuildConfig | None = None
) -> discord.CategoryChannel | None:
    """
    Encontra categoria de logs da guild.
    
    Args:
        guild: Guild para buscar categoria.
        guild_config: Configuração da guild (opcional).
    
    Returns:
        CategoryChannel ou None se não encontrada.
    """
    category_id = _get_config_id(guild_config, "log_category_id", "DEFAULT_LOG_CATEGORY_ID")
    if not category_id:
        return None
    
    category = guild.get_channel(category_id)
    if isinstance(category, discord.CategoryChannel):
        return category
    
    logger.debug(f"Categoria de logs não encontrada para guild {guild.id}")
    return None


# ============================================================================
# Role & Permission Helpers
# ============================================================================

def format_roles(roles: list[discord.Role]) -> str:
    """
    Formata lista de cargos em string.
    
    Args:
        roles: Lista de Role objects.
    
    Returns:
        String formatada com menções de cargos.
    
    Example:
        >>> format_roles([role1, role2])
        '@Role1 @Role2'
    """
    if not roles:
        return "Nenhum"

    visible: list[str] = []
    for role in roles:
        if role.is_default():
            continue

        # Evita renderizar "<@&id>" para cargos apagados, que aparece como
        # "@cargo desconhecido" no Discord.
        guild_role = role.guild.get_role(int(role.id))
        if guild_role is not None:
            visible.append(guild_role.mention)
            continue

        role_name = str(getattr(role, "name", "") or "").strip()
        if role_name:
            visible.append(f"@{role_name} (removido)")
        else:
            visible.append(f"Cargo removido ({int(role.id)})")

    return " ".join(visible) if visible else "Nenhum"


def hierarchy_blocked(
    actor: discord.Member,
    target: discord.Member,
    bot_member: discord.Member
) -> bool:
    """
    Verifica se ação está bloqueada por hierarquia de cargos.
    
    Ação é bloqueada se target:
    - É admin, OU
    - Tem cargo >= ao bot, OU
    - Tem cargo >= ao actor (exceto se actor é dono)
    
    Args:
        actor: Membro executando ação.
        target: Membro sendo alvo da ação.
        bot_member: Membro bot.
    
    Returns:
        True se ação está bloqueada, False caso contrário.
    """
    # Admin não pode ser tocado
    if target.guild_permissions.administrator:
        return True
    
    # Target precisa estar abaixo do bot
    if target.top_role >= bot_member.top_role:
        return True
    
    # Actor é dono?
    if actor.guild.owner_id == actor.id:
        return False
    
    # Target precisa estar abaixo do actor
    return target.top_role >= actor.top_role


# ============================================================================
# Permission Shortcuts (delegates to utils.permissions)
# ============================================================================

is_admin = permissions.is_admin
can_use_mod_commands = permissions.can_use_mod_commands
can_use_ban_command = permissions.can_use_ban_command
can_use_kick_command = permissions.can_use_kick_command
can_manage_channels = permissions.can_manage_channels
can_manage_roles = permissions.can_manage_roles
can_manage_messages = permissions.can_manage_messages


# ============================================================================
# Command Role Checking
# ============================================================================

def has_command_role(member: discord.Member, guild_config: GuildConfig | None, command_name: str) -> bool:
    """
    Verifica se membro tem cargo necessário para comando.
    
    Se o comando não tem restriçõesde cargo, todos podem usar.
    
    Args:
        member: Membro tentando usar comando.
        guild_config: Configuração da guild.
        command_name: Nome do comando.
    
    Returns:
        True se pode usar, False caso contrário.
    """
    if not isinstance(member, discord.Member) or guild_config is None:
        return False
    
    mapping = getattr(guild_config, "command_role_ids", {}) or {}
    if command_name not in mapping:
        return True  # Sem restrição
    
    allowed = mapping.get(command_name) or []
    if not allowed:
        return True  # Sem restrição
    
    member_role_ids = {role.id for role in member.roles}
    return any(role_id in member_role_ids for role_id in allowed)


async def ensure_module_enabled(
    interaction: discord.Interaction,
    module_name: str,
    guild_config: GuildConfig | None = None
) -> bool:
    """
    Verifica se módulo está habilitado, responde se não.
    
    Se módulo desativado, envia resposta ephemeral e retorna False.
    Marca command log como skip para não registrar.
    
    Args:
        interaction: Discord interaction.
        module_name: Nome do módulo (ex: "logs", "moderation").
        guild_config: Configuração da guild (busca se None).
    
    Returns:
        True se módulo habilitado, False caso contrário.
    """
    if interaction.guild is None:
        return True
    
    if guild_config is None:
        guild_config = await get_guild_config(interaction.guild.id)
    
    if permissions.module_enabled(guild_config, module_name):
        return True
    
    # Módulo desativado
    mark_skip_command_log(interaction)
    content = f"Módulo {module_name} desativado."
    
    try:
        if interaction.response.is_done():
            await interaction.followup.send(content, ephemeral=True)
        else:
            await interaction.response.send_message(content, ephemeral=True)
    except (discord.HTTPException, discord.NotFound):
        pass
    
    return False


# ============================================================================
# Voice Helpers
# ============================================================================

async def set_voice_mute(member: discord.Member, muted: bool) -> None:
    """
    Muta ou desmuta membro no voice.
    
    Args:
        member: Membro em voice.
        muted: True para mutar, False para desmutar.
    """
    if member.voice is None:
        return
    
    # Já está no estado desejado
    if member.voice.mute == muted:
        return
    
    try:
        await member.edit(mute=muted, reason="Punishment")
    except (discord.Forbidden, discord.HTTPException) as exc:
        logger.debug(f"Erro ao mutar {member.id}: {exc}")


# ============================================================================
# Interaction Helpers
# ============================================================================

async def safe_defer(
    interaction: discord.Interaction,
    ephemeral: bool = False
) -> bool:
    """
    Faz defer seguro de interaction.
    
    Evita erro se interaction já foi respondida.
    
    Args:
        interaction: Discord interaction.
        ephemeral: Se True, resposta é ephemeral.
    
    Returns:
        True se deferido com sucesso, False se já respondido/erro.
    """
    if interaction.response.is_done():
        return False
    
    try:
        await interaction.response.defer(ephemeral=ephemeral)
        return True
    except (discord.NotFound, discord.HTTPException):
        return False


# ============================================================================
# Command Logging
# ============================================================================

_command_log_skip_ids: Set[int] = set()


def mark_skip_command_log(interaction: discord.Interaction) -> None:
    """
    Marca interaction para pular log de comando.
    
    Útil para comandos que já enviam feedback ao usuário.
    
    Args:
        interaction: Discord interaction.
    """
    _command_log_skip_ids.add(int(interaction.id))


def should_skip_command_log(interaction: discord.Interaction) -> bool:
    """
    Verifica se deve pular log para esta interaction.
    
    Args:
        interaction: Discord interaction.
    
    Returns:
        True se deve pular, False caso contrário.
    """
    interaction_id = int(interaction.id)
    if interaction_id in _command_log_skip_ids:
        _command_log_skip_ids.discard(interaction_id)
        return True
    return False


class CommandLogError(Exception):
    """Exceção para erros que já foram logados customamente."""
    def __init__(self, message: str):
        super().__init__(message)
        self.log_message = message


def _log_command(
    interaction: discord.Interaction,
    command_name: str,
    elapsed_ms: float,
    error: Exception | None = None
) -> None:
    """
    Loga execução de comando.
    
    Args:
        interaction: Discord interaction.
        command_name: Nome do comando.
        elapsed_ms: Tempo em millisegundos.
        error: Exceção se houve erro, None se sucesso.
    """
    user = interaction.user
    guild = interaction.guild or "DM"
    
    if error is None:
        logger.info(f"Comando '{command_name}' executado por {user} em {guild} ({elapsed_ms:.0f}ms)")
    else:
        logger.error(
            f"Comando '{command_name}' falhou para {user} em {guild}: {error}",
            exc_info=True
        )


def command_logger(command_name: str):
    """
    Decorator para logar execução de comandos.
    
    Loga sucesso/erro e tempo de execução.
    Respecta mark_skip_command_log().
    
    Args:
        command_name: Nome do comando para log.
    
    Usage:
        @command_logger("ban")
        async def slash_ban(interaction, user):
            ...
    """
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
                # Não logar CheckFailure (permissões)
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
    user = f"{interaction.user} ({interaction.user.id})" if interaction.user else "unknown"
    guild = str(interaction.guild.id) if interaction.guild else "DM"
    if exc is None:
        status = "ok"
    else:
        log_message = getattr(exc, "log_message", "")
        status = f"error={log_message}" if log_message else f"error={type(exc).__name__}"
    logger.info(
        "cmd.exec name=%s status=%s user=%s guild=%s elapsed_ms=%.1f",
        command_name,
        status,
        user,
        guild,
        elapsed_ms,
    )
    if interaction.guild:
        asyncio.create_task(_safe_log_command_channel(interaction, command_name, exc))


# ============================================================================
# Advanced Command Logging (to log channel)
# ============================================================================

def _format_command_value(interaction: discord.Interaction, option: dict) -> str:
    """
    Formata um valor de opção de comando para log.
    
    Tenta resolver IDs de usuário, role, canal para mentions.
    
    Args:
        interaction: Discord interaction.
        option: Dicionário com dados da opção.
    
    Returns:
        String formatada do valor.
    """
    value = option.get("value")
    opt_type = option.get("type")
    
    if value is None:
        return "None"
    
    try:
        type_enum = discord.AppCommandOptionType(opt_type)
    except ValueError:
        type_enum = None
    
    # Tentar resolver mentions
    if interaction.guild and type_enum:
        try:
            if type_enum == discord.AppCommandOptionType.user:
                member = interaction.guild.get_member(int(value))
                if member:
                    return member.mention
            elif type_enum == discord.AppCommandOptionType.role:
                role = interaction.guild.get_role(int(value))
                if role:
                    return role.mention
            elif type_enum == discord.AppCommandOptionType.channel:
                channel = interaction.guild.get_channel(int(value))
                if channel:
                    return channel.mention
            elif type_enum == discord.AppCommandOptionType.mentionable:
                member = interaction.guild.get_member(int(value))
                if member:
                    return member.mention
                role = interaction.guild.get_role(int(value))
                if role:
                    return role.mention
        except (ValueError, AttributeError):
            pass
    
    # Valores booleanos
    if type_enum == discord.AppCommandOptionType.boolean:
        return "sim" if value else "não"
    
    return str(value)


def _format_command_text(interaction: discord.Interaction, command_name: str) -> str:
    """
    Formata comando com opções para log legível.
    
    Exemplo: "/ban user:John reason:spam"
    
    Args:
        interaction: Discord interaction.
        command_name: Nome do comando.
    
    Returns:
        String formatada do comando.
    """
    base_name = f"/{command_name}"
    data = interaction.data or {}
    options = data.get("options", [])
    parts = [base_name]

    def walk(opts):
        """Caminha recursivamente por subcomandos e opções."""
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
    interaction: discord.Interaction,
    command_name: str,
    exc: Exception | None
) -> None:
    """
    Loga comando formatado em canal de logs.
    
    Envia embed com detalhes do comando (membro, canal, comando, status).
    
    Args:
        interaction: Discord interaction.
        command_name: Nome do comando.
        exc: Exceção se erro, None se sucesso.
    """
    from app.discord_helpers import LOGS_COMANDOS, ensure_log_channel

    if interaction.guild is None:
        return
    
    try:
        guild_config = await get_guild_config(interaction.guild.id)
        channel = await ensure_log_channel(
            interaction.guild,
            LOGS_COMANDOS,
            guild_config=guild_config
        )
        if channel is None:
            return
        
        # Preparar dados
        user = interaction.user.mention if interaction.user else "desconhecido"
        channel_text = interaction.channel.mention if interaction.channel else "DM"
        command_text = _format_command_text(interaction, command_name)
        
        # Status
        if exc is None:
            status = "✅ OK"
            color = discord.Color.blue()
        else:
            log_message = getattr(exc, "log_message", "")
            status = f"❌ Erro: {log_message}" if log_message else f"❌ Erro: {type(exc).__name__}"
            color = discord.Color.red()
        
        # Embed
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
    except Exception as exc:
        logger.debug(f"Erro ao logar comando em canal: {exc}")


async def _safe_log_command_channel(
    interaction: discord.Interaction,
    command_name: str,
    exc: Exception | None
) -> None:
    """
    Wrapper seguro para _log_command_channel.
    
    Suprime erros para evitar impactar execução do comando.
    
    Args:
        interaction: Discord interaction.
        command_name: Nome do comando.
        exc: Exceção se erro, None se sucesso.
    """
    try:
        await _log_command_channel(interaction, command_name, exc)
    except Exception:
        # Silenciosamente falha para não afetar comando
        pass
