"""
Help Command

Displays comprehensive command menu with available commands, syntax, and permissions.
Includes guild-specific prefix and enabled slash commands in output.
"""

from typing import Optional, Set

import discord

import config
from app.bot_instance import bot
from app.commands.guard_helpers import get_ready_config
from app.utils import command_logger
from db.models import GuildConfig


@bot.tree.command(name="help", description="Mostrar menu de ajuda")
@command_logger("help")
async def help_command(interaction: discord.Interaction) -> None:
    """Display help menu with available commands and syntax.
    
    Args:
        interaction: Discord interaction context.
    """
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    embed = _build_help_embed(guild_config)
    await interaction.response.send_message(embed=embed, ephemeral=True)


def _prefix_text(guild_config: Optional[GuildConfig]) -> str:
    """Extract prefix from guild config with fallback to default.
    
    Args:
        guild_config: GuildConfig instance (may be None).
        
    Returns:
        Configured prefix string, guaranteed non-empty.
    """
    return str(getattr(guild_config, "prefix", "") or config.DEFAULT_PREFIX or "!").strip() or "!"


def _slash_enabled_set(guild_config: Optional[GuildConfig]) -> Set[str]:
    """Extract set of slash-enabled command names from guild config.
    
    Handles legacy "unlok" typo by mapping to "unlock" if needed.
    
    Args:
        guild_config: GuildConfig instance (may be None).
        
    Returns:
        Set of lowercase command names that have slash variants enabled.
    """
    values = getattr(guild_config, "slash_enabled_commands", []) or []
    names = {str(name).strip().lower() for name in values if str(name).strip()}
    if "unlok" in names and "unlock" not in names:
        names.add("unlock")
    return names


def _command_label(name: str, prefix: str, slash_enabled: Set[str]) -> str:
    """Format command label showing available invocation methods.
    
    Args:
        name: Command name.
        prefix: Guild prefix.
        slash_enabled: Set of slash-enabled commands.
        
    Returns:
        Formatted string like "`/name` or `!name`" or "`!name`" only.
    """
    if name.lower() in slash_enabled:
        return f"`/{name}` ou `{prefix}{name}`"
    return f"`{prefix}{name}`"


def _build_help_embed(guild_config: Optional[GuildConfig] = None) -> discord.Embed:
    """Build comprehensive help menu embed.
    
    Displays all available commands organized by category, with syntax and
    permission requirements. Shows guild-specific configuration (prefix, 
    enabled slash commands).
    
    Args:
        guild_config: GuildConfig instance (may be None).
        
    Returns:
        Formatted discord.Embed ready for sending.
    """
    prefix = _prefix_text(guild_config)
    slash_enabled = _slash_enabled_set(guild_config)
    slash_summary = ", ".join(f"/{name}" for name in sorted(slash_enabled)) or "nenhum"

    embed = discord.Embed(
        title="Ajuda - Menu de Comandos",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.description = (
        f"Prefixo atual: `{prefix}`\n"
        f"Slash ativos neste servidor: {slash_summary}\n"
        "Os demais comandos funcionam apenas por prefixo."
    )
    embed.add_field(
        name="Moderacao",
        value=(
            f"{_command_label('ban', prefix, slash_enabled)} usuario* motivo* apagar_mensagens(0-7)\n"
            f"{_command_label('unban', prefix, slash_enabled)} usuario_id* motivo*\n"
            f"{_command_label('kick', prefix, slash_enabled)} usuario* motivo*\n"
            f"{_command_label('mutar', prefix, slash_enabled)} usuario* motivo* tempo(opc)\n"
            f"{_command_label('castigo', prefix, slash_enabled)} usuario* motivo* tempo(opc)\n"
            f"{_command_label('unmute', prefix, slash_enabled)} usuario* motivo(opc)\n"
            f"{_command_label('addcargo', prefix, slash_enabled)} usuario* cargo* motivo(opc)\n"
            f"{_command_label('removercargo', prefix, slash_enabled)} usuario* cargo* motivo(opc)\n"
            f"{_command_label('setusername', prefix, slash_enabled)} nome*\n"
            f"{_command_label('setavatar', prefix, slash_enabled)} imagem*\n"
            f"{_command_label('setbanner', prefix, slash_enabled)} imagem*"
        ),
        inline=False,
    )
    embed.add_field(
        name="Mensagens",
        value=(
            f"{_command_label('limpar', prefix, slash_enabled)} quantidade*(1-200)\n"
            f"{_command_label('purge', prefix, slash_enabled)} quantidade(opc) dias(opc)\n"
            f"{_command_label('limparall', prefix, slash_enabled)}\n"
            f"{_command_label('nuke', prefix, slash_enabled)} motivo(opc)"
        ),
        inline=False,
    )
    embed.add_field(
        name="Call / Voz",
        value=(
            f"{_command_label('lock', prefix, slash_enabled)} canal(opc)\n"
            f"{_command_label('unlock', prefix, slash_enabled)} canal(opc)\n"
            f"{_command_label('tempo-call', prefix, slash_enabled)}\n"
            f"{_command_label('top-call', prefix, slash_enabled)}\n"
            f"{_command_label('reset-call', prefix, slash_enabled)} usuario(opc)\n"
            "Se nao informar canal, usa a call onde voce esta."
        ),
        inline=False,
    )
    embed.add_field(
        name="Utilidade",
        value=(
            f"{_command_label('help', prefix, slash_enabled)}\n"
            f"{_command_label('health', prefix, slash_enabled)} usar_db(opc)\n"
            f"{_command_label('perfil', prefix, slash_enabled)} usuario(opc)\n"
            f"{_command_label('rank', prefix, slash_enabled)} usuario(opc)\n"
            f"{_command_label('top-xp', prefix, slash_enabled)}\n"
            f"{_command_label('reset-xp', prefix, slash_enabled)} usuario(opc)"
        ),
        inline=False,
    )
    embed.add_field(
        name="Formatos",
        value=(
            "tempo: 10m, 2h, 1d\n"
            "usuario_id: apenas numeros (aceita <@id>)\n"
            "apagar_mensagens: 0-7 dias"
        ),
        inline=False,
    )
    embed.add_field(
        name="Permissoes",
        value=(
            "Moderacao exige permissao de moderar/banir/expulsar.\n"
            "Cargos exige permissao para gerenciar cargos.\n"
            "Lock/unlock exige permissao para gerenciar canais.\n"
            "Limpar exige gerenciar mensagens ou admin.\n"
            "Comandos respeitam hierarquia de cargos."
        ),
        inline=False,
    )
    return embed
