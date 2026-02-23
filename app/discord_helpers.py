"""
Helpers para operações comuns com Discord.

Inclui funções para logs, punições, permissões, audit log caching e etc.
"""

import time
from typing import Optional

import discord

import config
from db.repositories import get_guild_config
from app.utils import get_log_category, is_admin, mark_skip_command_log
from utils.permissions import module_enabled as _module_enabled
from utils.logger import get_logger

logger = get_logger(__name__)

# ============================================================================
# Log Channel Names
# ============================================================================

LOG_PREFIX = "⚙️・"
"""Prefixo para canais de log."""

LOGS_ENTRADA = f"{LOG_PREFIX}entrada"
LOGS_SAIDA = f"{LOG_PREFIX}saída"
LOGS_PUNICOES = f"{LOG_PREFIX}punições"
LOGS_CARGOS = f"{LOG_PREFIX}cargos"
LOGS_MENSAGENS = f"{LOG_PREFIX}mensagens"
LOGS_BOOST = f"{LOG_PREFIX}boost"
LOGS_VOZ = f"{LOG_PREFIX}call"
LOGS_COMANDOS = f"{LOG_PREFIX}comandos"
LOGS_TEMPO_CALL = f"{LOG_PREFIX}tempo-call"
LOGS_URL = f"{LOG_PREFIX}url"
LOGS_CANAIS = f"{LOG_PREFIX}canais"
LOGS_ERROS = f"{LOG_PREFIX}erros"
LOGS_BANS = f"{LOG_PREFIX}bans"
LOGS_KICKS = f"{LOG_PREFIX}kick"
LOGS_BOT_ADD = f"{LOG_PREFIX}bot-add"
LOGS_INSTA = f"{LOG_PREFIX}log-insta"
LOGS_MUTE = f"{LOG_PREFIX}mute"
LOGS_VIP = f"{LOG_PREFIX}log-vip"
LOGS_VIP_EXPIRY = f"{LOG_PREFIX}log-vip-expiracao"
LOGS_VIP_RENEWAL = f"{LOG_PREFIX}log-vip-renovacao"
LOGS_WARN = f"{LOG_PREFIX}warn"
LOGS_SUGESTOES = f"{LOG_PREFIX}sugestoes"

"""Nomes de canais de log especializados."""

# Legacy names mapping for backward compatibility
LEGACY_LOG_NAMES = {
    LOGS_ENTRADA: ["logs-entrada", "entrada"],
    LOGS_SAIDA: ["logs-saida", "logs-saída", "saída", "saida"],
    LOGS_PUNICOES: ["logs-punicoes", "logs-punições", "punições", "punicoes"],
    LOGS_CARGOS: ["logs-cargos", "cargos"],
    LOGS_MENSAGENS: ["logs-mensagens", "mensagens"],
    LOGS_BOOST: ["logs-boost", "boost"],
    LOGS_VOZ: ["logs-voz", "call"],
    LOGS_COMANDOS: ["logs-comandos", "comandos"],
    LOGS_TEMPO_CALL: ["logs-tempo-call", "tempo-call"],
    LOGS_URL: ["log-de-url", "url"],
    LOGS_CANAIS: ["logs-canais", "canais"],
    LOGS_ERROS: ["logs-erros", "erros"],
    LOGS_BANS: ["bans"],
    LOGS_KICKS: ["kick"],
    LOGS_BOT_ADD: ["bot-add"],
    LOGS_INSTA: ["log-insta"],
    LOGS_MUTE: ["mute"],
    LOGS_VIP: ["log-vip", "logs-vip", "vip"],
    LOGS_VIP_EXPIRY: ["log-vip-expiracao", "log-vip-expiração", "vip-expiracao", "vip-expiração"],
    LOGS_VIP_RENEWAL: ["log-vip-renovacao", "log-vip-renovação", "vip-renovacao", "vip-renovação"],
    LOGS_WARN: ["warn", "logs-warn", "avisos"],
    LOGS_SUGESTOES: ["sugestoes", "sugestoes-log", "suggestions"],
}
"""Mapeamento de nomes antigos para compatibilidade."""

# ============================================================================
# Caching
# ============================================================================

log_channel_cache: dict[int, dict[str, int]] = {}
"""Cache de canais de log (guild_id -> {name -> channel_id})."""

punishment_role_cache: dict[int, dict[str, int]] = {}
"""Cache de cargos de punição (guild_id -> {mode -> role_id})."""

_audit_log_cache: dict[tuple, tuple[discord.User, float]] = {}
"""Cache de audit log (key -> (user, timestamp))."""


# ============================================================================
# Audit Log Caching
# ============================================================================

def _audit_action_key(action) -> int | str:
    """
    Converte action enum para chave cacheable.
    
    Args:
        action: Audit action (enum ou int).
    
    Returns:
        Int ou string da ação.
    """
    value = getattr(action, "value", None)
    if value is not None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return str(value)
    try:
        return int(action)
    except (TypeError, ValueError):
        return str(action)


def _get_audit_log_cache(key: tuple, ttl_seconds: int) -> Optional[discord.User]:
    """
    Busca user do cache de audit log se ainda válido.
    
    Args:
        key: Chave de cache (guild_id, action, target_id).
        ttl_seconds: Tempo de vida em segundos (0 = desabilita cache).
    
    Returns:
        User ou None se não encontrado/expirado.
    """
    ttl = max(0, int(ttl_seconds))
    if ttl == 0:
        return None
    
    cached = _audit_log_cache.get(key)
    if not cached:
        return None
    
    user, ts = cached
    if time.monotonic() - ts <= ttl:
        return user
    
    # Cache expirou
    _audit_log_cache.pop(key, None)
    return None


def _set_audit_log_cache(
    key: tuple,
    user: discord.User,
    ttl_seconds: int
) -> None:
    """
    Armazena user no cache de audit log.
    
    Limpa entradas expiradas se cache fica grande.
    
    Args:
        key: Chave de cache.
        user: User que realizou ação.
        ttl_seconds: Tempo de vida em segundos.
    """
    ttl = max(0, int(ttl_seconds))
    if ttl == 0:
        return
    
    _audit_log_cache[key] = (user, time.monotonic())
    
    # Cleanup se cache tem muitas entradas
    if len(_audit_log_cache) > 500:
        cutoff = time.monotonic() - ttl
        for cache_key, (_, ts) in list(_audit_log_cache.items()):
            if ts < cutoff:
                _audit_log_cache.pop(cache_key, None)


# ============================================================================
# Permission Overwrite Helpers
# ============================================================================

def _set_overwrite_false(overwrite: discord.PermissionOverwrite, attr: str) -> bool:
    """
    Define um atributo de permissão como False se não for.
    
    Args:
        overwrite: Objeto de permissão.
        attr: Nome do atributo.
    
    Returns:
        True se foi modificado, False se já era False.
    """
    if getattr(overwrite, attr) is not False:
        setattr(overwrite, attr, False)
        return True
    return False


def _set_overwrite_true_if_none(overwrite: discord.PermissionOverwrite, attr: str) -> bool:
    """
    Define um atributo de permissão como True se for None.
    
    Args:
        overwrite: Objeto de permissão.
        attr: Nome do atributo.
    
    Returns:
        True se foi modificado, False se já tinha valor.
    """
    if getattr(overwrite, attr) is None:
        setattr(overwrite, attr, True)
        return True
    return False


# ============================================================================
# Punishment Role Management
# ============================================================================

async def apply_punishment_overwrites(
    channel: discord.abc.GuildChannel,
    role: discord.Role,
    mode: str
) -> None:
    """
    Aplica permissões de punição para um cargo em um canal.
    
    Modes:
    - "castigo": Remove send/speak, connections permitido
    - "mutado": Remove apenas speak
    
    Args:
        channel: Canal para aplicar.
        role: Cargo de punição.
        mode: Tipo de punição.
    """
    try:
        overwrite = channel.overwrites_for(role)
        needs_update = False
        
        is_text = isinstance(channel, (discord.TextChannel, discord.Thread))
        is_voice = isinstance(channel, (discord.VoiceChannel, discord.StageChannel))
        
        if mode == "castigo":
            # Castigo: sem escrever nem falar, mas pode conectar
            if is_text or is_voice:
                for attr in (
                    "send_messages",
                    "add_reactions",
                    "create_public_threads",
                    "create_private_threads",
                ):
                    if _set_overwrite_false(overwrite, attr):
                        needs_update = True
            
            if is_voice:
                if _set_overwrite_false(overwrite, "speak"):
                    needs_update = True
                if _set_overwrite_true_if_none(overwrite, "connect"):
                    needs_update = True
        
        else:  # mutado
            # Mute: apenas sem falar
            if is_voice and _set_overwrite_false(overwrite, "speak"):
                needs_update = True
        
        if needs_update:
            await channel.set_permissions(role, overwrite=overwrite)
            logger.debug(f"Overwrites aplicadas para {role.name} em {channel.name}")
    
    except discord.Forbidden:
        logger.warning(f"Sem permissão para aplicar overwrites em {channel.name}")
        return


async def ensure_punishment_role(
    guild: discord.Guild,
    role_name: str,
    role_id: int,
    mode: str
) -> Optional[discord.Role]:
    """
    Encontra ou cria cargo de punição.
    
    Busca por ID, depois por nome.
    Cachea resultado.
    
    Args:
        guild: Guild alvo.
        role_name: Nome para buscar.
        role_id: ID do cargo.
        mode: Tipo de punição (castigo/mutado).
    
    Returns:
        Role encontrado ou None.
    """
    role = guild.get_role(role_id) if role_id else None
    
    if role is None and role_name:
        role = discord.utils.get(guild.roles, name=role_name)
    
    if role is None:
        logger.debug(f"Cargo de punição '{role_name}' não encontrado em {guild.name}")
        return None
    
    punishment_role_cache.setdefault(guild.id, {})[mode] = role.id
    return role


def get_cached_punishment_role(
    guild: discord.Guild,
    mode: str,
    guild_config=None
) -> Optional[discord.Role]:
    """
    Busca cargo de punição com cache.
    
    Valida cache contra configuração atual da guild.
    
    Args:
        guild: Guild alvo.
        mode: Tipo de punição (castigo/mutado).
        guild_config: Configuração da guild (opcional).
    
    Returns:
        Role ou None se não encontrado.
    """
    cache = punishment_role_cache.get(guild.id, {})
    role_id = cache.get(mode)
    
    # Valores padrão
    default_castigo_id = int(getattr(config, "DEFAULT_CASTIGO_ROLE_ID", 0) or 0)
    default_mutado_id = int(getattr(config, "DEFAULT_MUTED_ROLE_ID", 0) or 0)
    
    # Validar cache contra config
    if role_id and guild_config is not None:
        if mode == "mutado":
            expected_id = (int(getattr(guild_config, "muted_role_id", 0) or 0)
                          or default_mutado_id)
        else:
            expected_id = (int(getattr(guild_config, "castigo_role_id", 0) or 0)
                          or default_castigo_id)
        
        if role_id != expected_id:
            cache.pop(mode, None)
            role_id = None
    
    # Tentar usar ID cacheado
    if role_id:
        role = guild.get_role(role_id)
        if role:
            return role
    
    # Buscar configuração
    config_role_id = default_castigo_id if mode == "castigo" else default_mutado_id
    if guild_config is not None:
        if mode == "mutado":
            config_role_id = (int(getattr(guild_config, "muted_role_id", 0) or 0)
                             or config_role_id)
        else:
            config_role_id = (int(getattr(guild_config, "castigo_role_id", 0) or 0)
                             or config_role_id)
    
    role = guild.get_role(config_role_id) if config_role_id else None
    if role:
        punishment_role_cache.setdefault(guild.id, {})[mode] = role.id
    
    return role


# ============================================================================
# Log Channel Management
# ============================================================================

async def ensure_log_channel(
    guild: discord.Guild,
    name: str,
    guild_config=None
) -> Optional[discord.TextChannel]:
    """
    Encontra ou cria canal de log.
    
    Busca em ordem:
    1. Log channel configurado especificamente
    2. Cache local
    3. Canal existente na categoria de logs
    4. Canal com nome legado (histórico)
    5. Criar novo canal
    
    Args:
        guild: Guild alvo.
        name: Nome do canal de log.
        guild_config: Configuração da guild (opcional).
    
    Returns:
        TextChannel encontrado ou criado, ou None.
    """
    # Carrega config se necessário
    if guild_config is None:
        guild_config = await get_guild_config(guild.id)
    
    # Verifica se logs estão habilitados
    if not _module_enabled(guild_config, "logs"):
        logger.debug(f"Logs desabilitados em {guild.name}")
        return None
    
    # Tenta usar log_channel_id configurado
    configured_id = (int(getattr(guild_config, "log_channel_id", 0) or 0)
                     if guild_config else 0)
    if configured_id:
        channel = guild.get_channel(configured_id)
        if isinstance(channel, discord.TextChannel):
            logger.debug(f"Usando canal de log configurado: {channel.name}")
            return channel
    
    # Obtém categoria de logs
    category = get_log_category(guild, guild_config)
    if category is None:
        logger.warning(f"Categoria de logs não encontrada em {guild.name}")
        return None
    
    # Verifica cache local
    cached = log_channel_cache.get(guild.id, {}).get(name)
    if cached:
        channel = guild.get_channel(cached)
        if isinstance(channel, discord.TextChannel):
            logger.debug(f"Canal de log encontrado no cache: {channel.name}")
            return channel
    
    # Busca na categoria existente
    for channel in category.text_channels:
        if channel.name == name:
            log_channel_cache.setdefault(guild.id, {})[name] = channel.id
            logger.debug(f"Canal de log encontrado na categoria: {channel.name}")
            return channel
    
    # Tenta migrar nomes legados
    legacy_names = LEGACY_LOG_NAMES.get(name, [])
    if legacy_names:
        for channel in category.text_channels:
            if channel.name in legacy_names:
                try:
                    await channel.edit(name=name, reason="Renomear canal de logs")
                    log_channel_cache.setdefault(guild.id, {})[name] = channel.id
                    logger.info(f"Canal de logs migrado: {channel.name} → {name}")
                    return channel
                except (discord.Forbidden, discord.HTTPException) as e:
                    logger.warning(f"Erro ao renomear canal de logs: {e}")
                    pass
    
    # Cria novo canal
    try:
        channel = await guild.create_text_channel(
            name,
            category=category,
            reason="Canal de logs"
        )
        log_channel_cache.setdefault(guild.id, {})[name] = channel.id
        logger.info(f"Canal de logs criado: {name}")
        return channel
    
    except discord.Forbidden:
        logger.error(f"Sem permissão para criar canal de logs em {guild.name}")
        return None


async def ensure_command_channel(
    interaction: discord.Interaction,
    guild_config=None
) -> bool:
    """
    Verifica se comando está sendo executado no canal permitido.
    
    Admins podem usar em qualquer canal.
    Usuários normais limitados ao channel_id configurado.
    
    Args:
        interaction: Interação obtida.
        guild_config: Configuração da guild (opcional).
    
    Returns:
        True se permitido, False caso contrário (já respondeu).
    """
    if interaction.guild is None:
        return True
    
    # Carrega config se necessário
    if guild_config is None:
        guild_config = await get_guild_config(interaction.guild.id)
    
    # Admins sempre permitidos
    if is_admin(interaction.user, guild_config):
        return True
    
    # Obtém canal configurado
    channel_id = (int(getattr(guild_config, "command_channel_id", 0) or 0)
                  if guild_config else 0)
    if not channel_id:
        return True
    
    # Verifica se está no canal correto
    if interaction.channel_id == channel_id:
        return True
    
    # Rejeita e informa
    mark_skip_command_log(interaction)
    channel_ref = f"<#{channel_id}>"
    content = f"Use este comando no canal {channel_ref}."
    
    try:
        if interaction.response.is_done():
            await interaction.followup.send(content, ephemeral=True)
        else:
            await interaction.response.send_message(content, ephemeral=True)
    except discord.HTTPException as e:
        logger.warning(f"Erro ao responder sobre canal: {e}")
    
    return False


# ============================================================================
# Audit Log Utilities
# ============================================================================

async def log_punishment(
    guild: discord.Guild,
    title: str,
    color: int,
    description: str,
    guild_config=None,
    source: str | None = None,
) -> None:
    """
    Registra ação de punição em canal específico.
    
    Args:
        guild: Guild alvo.
        title: Título do embed.
        color: Cor do embed (int).
        description: Descrição da ação.
        guild_config: Configuração da guild (opcional).
        source: Origem da ação (texto adicional, opcional).
    """
    channel = await ensure_log_channel(
        guild,
        LOGS_PUNICOES,
        guild_config=guild_config
    )
    if channel is None:
        return
    
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow()
    )
    if source:
        embed.add_field(name="Origem:", value=source, inline=False)
    
    try:
        await channel.send(embed=embed)
    except discord.HTTPException as e:
        logger.warning(f"Erro ao enviar log de punição: {e}")


async def log_ban_action(
    guild: discord.Guild,
    title: str,
    color: int,
    description: str,
    guild_config=None,
    source: str | None = None,
) -> None:
    """
    Registra ação de banimento em canal específico.
    
    Args:
        guild: Guild alvo.
        title: Título do embed.
        color: Cor do embed (int).
        description: Descrição do banimento.
        guild_config: Configuração da guild (opcional).
        source: Origem da ação (texto adicional, opcional).
    """
    channel = await ensure_log_channel(
        guild,
        LOGS_BANS,
        guild_config=guild_config
    )
    if channel is None:
        return
    
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow()
    )
    if source:
        embed.add_field(name="Origem:", value=source, inline=False)
    
    try:
        await channel.send(embed=embed)
    except discord.HTTPException as e:
        logger.warning(f"Erro ao enviar log de banimento: {e}")


async def log_kick_action(
    guild: discord.Guild,
    title: str,
    color: int,
    description: str,
    guild_config=None,
    source: str | None = None,
) -> None:
    """
    Registra ação de expulsão em canal específico.
    
    Args:
        guild: Guild alvo.
        title: Título do embed.
        color: Cor do embed (int).
        description: Descrição da expulsão.
        guild_config: Configuração da guild (opcional).
        source: Origem da ação (texto adicional, opcional).
    """
    channel = await ensure_log_channel(
        guild,
        LOGS_KICKS,
        guild_config=guild_config
    )
    if channel is None:
        return
    
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow()
    )
    if source:
        embed.add_field(name="Origem:", value=source, inline=False)
    
    try:
        await channel.send(embed=embed)
    except discord.HTTPException as e:
        logger.warning(f"Erro ao enviar log de expulsão: {e}")


# ============================================================================
# Audit Log Moderator Detection
# ============================================================================

async def find_role_moderator(
    guild: discord.Guild,
    target_id: int,
    cache_ttl_seconds: int | None = None
) -> Optional[discord.User]:
    """
    Encontra quem modificou cargo de membro.
    
    Busca audit log por entry com ação member_role_update.
    Usa cache para evitar requisiçõe repetidas.
    
    Args:
        guild: Guild alvo.
        target_id: ID do membro alvo.
        cache_ttl_seconds: TTL do cache em segundos (recolhe de config se None).
    
    Returns:
        User que modificou ou None.
    """
    cache_key = (guild.id, "member_role_update", target_id)
    
    if cache_ttl_seconds is None:
        cache_ttl_seconds = int(getattr(config, "DEFAULT_AUDIT_LOG_CACHE_SECONDS", 0) or 0)
    
    # Verifica cache
    cached = _get_audit_log_cache(cache_key, cache_ttl_seconds)
    if cached:
        logger.debug(f"Moderador encontrado no cache para {target_id}")
        return cached
    
    # Busca audit log
    try:
        async for entry in guild.audit_logs(
            limit=5,
            action=discord.AuditLogAction.member_role_update
        ):
            if entry.target and entry.target.id == target_id:
                _set_audit_log_cache(cache_key, entry.user, cache_ttl_seconds)
                logger.debug(f"Moderador encontrado: {entry.user.name}")
                return entry.user
    
    except discord.Forbidden:
        logger.warning(f"Sem permissão para ler audit log em {guild.name}")
        return None
    
    return None


async def find_voice_moderator(
    guild: discord.Guild,
    target_id: int,
    action: discord.AuditLogAction,
    max_age_seconds: int = 10,
    expected_channel_id: int | None = None,
    strict: bool = False,
    cache_ttl_seconds: int | None = None
) -> Optional[discord.User]:
    """
    Encontra quem realizou ação em voz (kick/mute/move).
    
    Busca audit log com matching:
    - Ação especificada
    - Alvo é o membro
    - Se strict=False, também aceita ações com count=1 (desistência)
    - Filtra por tempo máximo
    
    Args:
        guild: Guild alvo.
        target_id: ID do membro afetado.
        action: Tipo de audit log action.
        max_age_seconds: Idade máxima da entry (0 = sem limite).
        expected_channel_id: Se set, filtra por canal (para voice).
        strict: Se True, apenas permite entradas exatas (não fallback).
        cache_ttl_seconds: TTL do cache (recolhe de config se None).
    
    Returns:
        User que fez ação ou None.
    """
    cache_key = (
        guild.id,
        _audit_action_key(action),
        target_id,
        expected_channel_id,
        strict
    )
    
    if cache_ttl_seconds is None:
        cache_ttl_seconds = int(getattr(config, "DEFAULT_AUDIT_LOG_CACHE_SECONDS", 0) or 0)
    
    # Verifica cache
    cached = _get_audit_log_cache(cache_key, cache_ttl_seconds)
    if cached:
        return cached
    
    # Busca audit log
    try:
        async for entry in guild.audit_logs(limit=5, action=action):
            # Match exato: target_id
            if entry.target and entry.target.id == target_id:
                if max_age_seconds > 0:
                    now = discord.utils.utcnow()
                    age = (now - entry.created_at).total_seconds()
                    if age > max_age_seconds:
                        return None
                
                _set_audit_log_cache(cache_key, entry.user, cache_ttl_seconds)
                logger.debug(f"Moderador de voz encontrado: {entry.user.name}")
                return entry.user
            
            # Se strict, pula fallback
            if strict:
                continue
            
            # Fallback: count=1 + channel match (para voice actions)
            extra = getattr(entry, "extra", None)
            count = getattr(extra, "count", None)
            channel = getattr(extra, "channel", None)
            channel_id = getattr(channel, "id", None) if channel else None
            
            if count == 1 and (expected_channel_id is None or expected_channel_id == channel_id):
                if max_age_seconds > 0:
                    now = discord.utils.utcnow()
                    age = (now - entry.created_at).total_seconds()
                    if age > max_age_seconds:
                        continue
                
                _set_audit_log_cache(cache_key, entry.user, cache_ttl_seconds)
                logger.debug(f"Moderador de voz encontrado (fallback): {entry.user.name}")
                return entry.user
    
    except discord.Forbidden:
        logger.warning(f"Sem permissão para ler audit log em {guild.name}")
        return None
    
    return None


async def find_recent_voice_actor(
    guild: discord.Guild,
    action: discord.AuditLogAction,
    max_age_seconds: int = 10,
    expected_channel_id: int | None = None,
    allow_multi: bool = False
) -> Optional[discord.User]:
    """
    Encontra ator mais recente de ação em voz sem filtrar por target_id.
    
    Útil para detection de ações em massa (e.g., disconnect all).
    
    Args:
        guild: Guild alvo.
        action: Tipo de audit log action.
        max_age_seconds: Idade máxima da entry (0 = sem limite).
        expected_channel_id: Se set, filtra por canal.
        allow_multi: Se False, rejeita entries com count > 1.
    
    Returns:
        User mais recente ou None.
    """
    try:
        async for entry in guild.audit_logs(limit=5, action=action):
            now = discord.utils.utcnow()
            age = (now - entry.created_at).total_seconds()
            
            # Filtra por tempo
            if max_age_seconds > 0 and age > max_age_seconds:
                continue
            
            # Filtra por canal se esperado
            if expected_channel_id is not None:
                extra = getattr(entry, "extra", None)
                channel = getattr(extra, "channel", None) if extra else None
                channel_id = getattr(channel, "id", None) if channel else None
                
                if channel_id is not None and channel_id != expected_channel_id:
                    continue
                
                # Filtra por count
                count = getattr(extra, "count", None) if extra else None
                if count is not None:
                    if allow_multi and count < 1:
                        continue
                    if not allow_multi and count != 1:
                        continue
            
            logger.debug(f"Ator de voz recente encontrado: {entry.user.name}")
            return entry.user
    
    except discord.Forbidden:
        logger.warning(f"Sem permissão para ler audit log em {guild.name}")
        return None
    
    return None
