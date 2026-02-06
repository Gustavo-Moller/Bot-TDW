"""
Member Profile Command

Displays member information including join dates, roles, and profile banner.
Uses color-coded embeds based on member's top role color.
"""

from datetime import datetime
from typing import Optional

import discord
from discord import app_commands

from app.bot_instance import bot
from app.commands.interaction_helpers import (
    ensure_guild_interaction,
    resolve_member,
    send_public_followup,
)
from app.commands.guard_helpers import get_ready_config
from app.utils import command_logger, safe_defer


def _format_dt(value: Optional[datetime]) -> str:
    """Format datetime object to Brazilian date/time string format.
    
    Args:
        value: datetime object (may be None).
        
    Returns:
        Formatted string like "01/02/2026 14:30" or "N/A" if None.
    """
    if value is None:
        return "N/A"
    return value.strftime("%d/%m/%Y %H:%M")


def _format_roles(member: discord.Member, limit: int = 10) -> str:
    """Format member's roles as comma-separated mentions with overflow indicator.
    
    Args:
        member: Discord member object.
        limit: Maximum number of roles to display.
        
    Returns:
        Formatted roles string like "@role1 @role2 +3" or "Nenhum" if no roles.
    """
    roles = [role for role in member.roles if not role.is_default()]
    if not roles:
        return "Nenhum"
    roles = sorted(roles, key=lambda r: r.position, reverse=True)
    shown = roles[:limit]
    text = " ".join(role.mention for role in shown)
    if len(roles) > limit:
        text = f"{text} +{len(roles) - limit}"
    return text


def _build_profile_embed(member: discord.Member) -> discord.Embed:
    """Build profile embed with member information.
    
    Includes: username, ID, account creation date, server join date, and roles.
    Color is based on member's top role, or blurple if no colored role.
    
    Args:
        member: Discord member object to build profile for.
        
    Returns:
        Formatted discord.Embed ready for sending.
    """
    color = member.top_role.color if member.top_role and member.top_role.color.value else discord.Color.blurple()
    embed = discord.Embed(
        title="Perfil",
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    embed.set_author(name=f"{member} ({member.display_name})", icon_url=member.display_avatar.url)
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="Usuario", value=member.mention, inline=True)
    embed.add_field(name="ID", value=str(member.id), inline=True)
    embed.add_field(name="Conta criada", value=_format_dt(member.created_at), inline=True)
    embed.add_field(name="Entrou no servidor", value=_format_dt(member.joined_at), inline=True)
    embed.add_field(name="Cargos", value=_format_roles(member), inline=False)
    return embed


async def _get_banner_url(member: discord.Member) -> Optional[str]:
    """Fetch member's profile banner URL if available.
    
    First checks member object's banner attribute, then fetches full user
    object if needed. Returns None if banner not set or fetch fails.
    
    Args:
        member: Discord member object.
        
    Returns:
        Banner image URL as string, or None if not available.
    """
    banner = getattr(member, "banner", None)
    if banner:
        return banner.url
    try:
        user = await bot.fetch_user(member.id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None
    banner = getattr(user, "banner", None)
    return banner.url if banner else None


@bot.tree.command(name="perfil", description="Mostrar perfil do usuario")
@app_commands.describe(usuario="Usuario opcional")
@command_logger("perfil")
async def perfil(interaction: discord.Interaction, usuario: Optional[discord.Member] = None) -> None:
    """Display member profile with information and banner.
    
    Args:
        interaction: Discord interaction context.
        usuario: Optional target member (defaults to interaction user).
    """
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction)
    if not await ensure_guild_interaction(interaction):
        return

    member = resolve_member(interaction, usuario)
    if member is None:
        await interaction.followup.send("Nao consegui carregar este usuario.", ephemeral=True)
        return

    embed = _build_profile_embed(member)

    banner_url = await _get_banner_url(member)
    if banner_url:
        embed.set_image(url=banner_url)

    await send_public_followup(interaction, guild_config, embed=embed)
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction)
    if not await ensure_guild_interaction(interaction):
        return

    member = resolve_member(interaction, usuario)
    if member is None:
        await interaction.followup.send("Nao consegui carregar este usuario.", ephemeral=True)
        return

    embed = _build_profile_embed(member)

    banner_url = await _get_banner_url(member)
    if banner_url:
        embed.set_image(url=banner_url)

    await send_public_followup(interaction, guild_config, embed=embed)
