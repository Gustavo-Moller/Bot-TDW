"""
Instância principal do Discord Bot.

Define intents, configuração de prefix e hook de resolução dinâmica de prefix.
"""

import discord
from discord.ext import commands

import config
from db.repositories import get_guild_config
from utils.logger import get_logger

logger = get_logger(__name__)

# ============================================================================
# Intent Configuration
# ============================================================================

INTENTS = discord.Intents.default()
INTENTS.guilds = True
"""Integentes para eventos de servidor."""

INTENTS.members = True
"""Integentes para eventos de membros (join, leave, update)."""

INTENTS.emojis_and_stickers = True
"""Integentes para emojis e adesivos."""

INTENTS.message_content = True
"""Integentes para conteúdo de mensagens (necessário para prefix commands)."""

INTENTS.voice_states = True
"""Integentes para eventos de voz (connect, disconnect, mute/deafen)."""


# ============================================================================
# Prefix Resolution
# ============================================================================

async def _resolve_prefix(bot: commands.Bot, message: discord.Message) -> list[str]:
    """
    Resolve o prefix dinamicamente baseado na guild.
    
    Procura pelo prefix configurado para a guild no banco.
    Se não encontrado, usa prefix padrão global.
    
    Args:
        bot: Instância do bot.
        message: Mensagem que acionou o prefixo.
    
    Returns:
        Lista com o prefix (discord.py exige lista).
    """
    # Prefix padrão global
    default_prefix = str(getattr(config, "DEFAULT_PREFIX", "!") or "!").strip()
    
    # Se for DM, usar prefix padrão
    if not message.guild:
        return [default_prefix]
    
    try:
        # Buscar prefix customizado da guild
        guild_config = await get_guild_config(message.guild.id)
        if guild_config and str(guild_config.prefix or "").strip():
            prefix = str(guild_config.prefix).strip()
            logger.debug(f"Prefix customizado para guild {message.guild.id}: {prefix}")
            return [prefix]
    except Exception as exc:
        logger.error(f"Erro ao buscar prefix da guild {message.guild.id}: {exc}")
    
    return [default_prefix]


# ============================================================================
# Bot Instance
# ============================================================================

bot = commands.Bot(
    command_prefix=_resolve_prefix,
    intents=INTENTS,
    help_command=None,
    sync_commands_debug=config.DEBUG,
)
"""
Instância principal do Discord Bot.

Configurado com:
- Commandos de prefixo dinâmico por guild
- Intents customizados
- Help command desabilitado (usar comando customizado)
- Sync debug habilitado em modo DEBUG
"""


# Events de Lifecycle
from datetime import datetime

# ... (imports)

@bot.event
async def on_ready() -> None:
    """Evento disparado quando o bot está pronto."""
    if not hasattr(bot, "start_time"):
        bot.start_time = datetime.now()
    logger.info(f"Bot conectado como {bot.user} (ID: {bot.user.id})")
    logger.info(f"Servidor(es) conectado(s): {len(bot.guilds)}")


@bot.event
async def on_error(event: str, *args, **kwargs) -> None:
    """Tratamento de erros em events."""
    logger.error(f"Erro em event '{event}':", exc_info=True)
