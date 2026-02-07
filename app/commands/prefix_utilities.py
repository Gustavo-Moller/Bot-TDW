"""
Prefix Utility Commands

Text-prefix based command variants for utilities (call time, XP, profile, health).
Duplicates functionality of slash commands but uses !command syntax.
Includes guild config validation and permission checking.
"""

import asyncio
import time
from typing import Optional

import discord
from discord.ext import commands

from db import repositories
from app.bot_instance import bot
from app.commands.call_time import _build_call_embed
from app.commands.profile import _build_profile_embed, _get_banner_url
from app.commands.xp import _build_rank_embed, _build_top_xp_embed, _voice_bonus_xp
from app.utils import can_manage_messages, is_admin
from db.models import GuildConfig
from db.repositories import get_guild_config
from utils.permissions import module_enabled
from app.voice.time import format_duration, reset_voice_tracking
from app.xp.levels import level_from_xp


async def _send_transient(
    ctx: commands.Context,
    content: Optional[str] = None,
    *,
    embed: Optional[discord.Embed] = None,
    delay_seconds: int = 5,
) -> None:
    """Send message with optional auto-deletion after delay.
    
    Sends ephemeral-style message by auto-deleting after delay seconds.
    Silently catches errors if send/delete fails.
    
    Args:
        ctx: Command context.
        content: Message text content (optional).
        embed: Discord embed (optional).
        delay_seconds: Seconds to wait before deletion.
    """
    try:
        message = await ctx.send(content=content, embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        return
    if delay_seconds <= 0:
        return
    try:
        await asyncio.sleep(delay_seconds)
        await message.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return


async def _ensure_prefix_ready(ctx: commands.Context, module_name: str) -> Optional[GuildConfig]:
    """Validate command preconditions for prefix commands.
    
    Checks:
    - Guild context (not DM)
    - Module enabled for guild
    - Admin/command role permissions
    - Command channel restriction (if configured)
    
    Sends error messages via _send_transient if validation fails.
    
    Args:
        ctx: Command context.
        module_name: Module name to check for enablement.
        
    Returns:
        GuildConfig if all checks pass, None otherwise (error replied).
    """
    if ctx.guild is None:
        await _send_transient(ctx, "Comando disponivel apenas em servidor.")
        return None
    guild_config = await get_guild_config(ctx.guild.id)
    if not module_enabled(guild_config, module_name):
        await _send_transient(ctx, f"Modulo {module_name} desativado.")
        return None
    command_name = getattr(ctx.command, "name", None)
    if command_name and not is_admin(ctx.author, guild_config):
        from app.utils import has_command_role

        if not has_command_role(ctx.author, guild_config, command_name):
            await _send_transient(ctx, "Sem permissao para usar este comando.")
            return None
    channel_id = int(getattr(guild_config, "command_channel_id", 0) or 0)
    if channel_id and not is_admin(ctx.author, guild_config):
        if ctx.channel is None or ctx.channel.id != channel_id:
            await _send_transient(ctx, f"Use este comando no canal <#{channel_id}>.")
            return None
    return guild_config


@bot.command(name="tempo-call")
async def tempo_call_prefix(ctx: commands.Context) -> None:
    """Display total voice call time (prefix variant).
    
    Args:
        ctx: Command context.
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    total_seconds = await repositories.get_voice_time_total(ctx.guild.id, ctx.author.id)
    total_text = format_duration(total_seconds)
    min_seconds = int(getattr(guild_config, "voice_call_min_seconds", 0) or 0)
    min_minutes = max(0, int(min_seconds // 60))
    embed = _build_call_embed("Tempo em call", discord.Color.blue())
    embed.add_field(name="Usuario", value=ctx.author.mention, inline=False)
    embed.add_field(name="Total acumulado", value=total_text, inline=False)
    embed.set_footer(text=f"Conta apenas sessoes >= {min_minutes} min.")
    delete_seconds = int(getattr(guild_config, "call_time_delete_seconds", 0) or 0)
    await _send_transient(ctx, embed=embed, delay_seconds=delete_seconds)


@bot.command(name="top-call")
async def top_call_prefix(ctx: commands.Context) -> None:
    """Display top 5 members by voice call time (prefix variant).
    
    Args:
        ctx: Command context.
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    rows = await repositories.get_top_voice_time(ctx.guild.id, limit=5)
    if not rows:
        await _send_transient(ctx, "Ainda nao ha dados de tempo em call.")
        return
    lines = []
    for idx, (user_id, total_seconds) in enumerate(rows, start=1):
        member = ctx.guild.get_member(int(user_id))
        user_text = member.mention if member else f"<@{user_id}>"
        lines.append(f"{idx}. {user_text} - {format_duration(int(total_seconds))}")
    embed = _build_call_embed("Top 5 tempo em call", discord.Color.purple())
    embed.description = "\n".join(lines)
    delete_seconds = int(getattr(guild_config, "top_call_delete_seconds", 0) or 0)
    await _send_transient(ctx, embed=embed, delay_seconds=delete_seconds)


@bot.command(name="reset-call")
async def reset_call_prefix(ctx: commands.Context, usuario: Optional[discord.Member] = None) -> None:
    """Reset voice call time (prefix variant, requires manage_messages).
    
    Args:
        ctx: Command context.
        usuario: Optional target member (defaults to command user).
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(ctx.author, guild_config):
        await _send_transient(ctx, "Sem permissao para resetar tempo em call.")
        return
    target = usuario or ctx.author
    await repositories.reset_voice_time(ctx.guild.id, target.id)
    await reset_voice_tracking(target)
    await _send_transient(ctx, f"Tempo em call de {target.mention} resetado.")


@bot.command(name="rank")
async def rank_prefix(ctx: commands.Context, usuario: Optional[discord.Member] = None) -> None:
    """Display XP rank and level (prefix variant).
    
    Args:
        ctx: Command context.
        usuario: Optional target member (defaults to command user).
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    member = usuario or ctx.author
    total_xp = await repositories.get_xp_total(ctx.guild.id, member.id)
    bonus_xp = await _voice_bonus_xp(member, guild_config)
    embed = _build_rank_embed(member, total_xp, bonus_xp)
    await _send_transient(ctx, embed=embed, delay_seconds=0)


@bot.command(name="top-xp")
async def top_xp_prefix(ctx: commands.Context) -> None:
    """Display top 10 members by XP (prefix variant).
    
    Args:
        ctx: Command context.
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    rows = await repositories.get_top_xp(ctx.guild.id, limit=10)
    if not rows:
        await _send_transient(ctx, "Ainda nao ha XP registrado.")
        return
    lines = []
    for idx, (user_id, total_xp) in enumerate(rows, start=1):
        member = ctx.guild.get_member(int(user_id))
        mention = member.mention if member else f"<@{user_id}>"
        level = level_from_xp(int(total_xp))
        lines.append(f"**{idx}.** {mention} — {int(total_xp)} XP (Nv {level})")
    embed = _build_top_xp_embed(lines)
    await _send_transient(ctx, embed=embed, delay_seconds=0)


@bot.command(name="reset-xp")
async def reset_xp_prefix(ctx: commands.Context, usuario: Optional[discord.Member] = None) -> None:
    """Reset XP to zero (prefix variant, requires manage_messages).
    
    Args:
        ctx: Command context.
        usuario: Optional target member (defaults to command user).
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(ctx.author, guild_config):
        await _send_transient(ctx, "Sem permissao para resetar XP.")
        return
    target = usuario or ctx.author
    await repositories.reset_xp(ctx.guild.id, target.id)
    await _send_transient(ctx, f"XP de {target.mention} resetado.")


@bot.command(name="perfil")
async def perfil_prefix(ctx: commands.Context, usuario: Optional[discord.Member] = None) -> None:
    """Display member profile with banner (prefix variant).
    
    Args:
        ctx: Command context.
        usuario: Optional target member (defaults to command user).
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    member = usuario or ctx.author
    embed = _build_profile_embed(member)
    banner_url = await _get_banner_url(member)
    if banner_url:
        embed.set_image(url=banner_url)
    await _send_transient(ctx, embed=embed, delay_seconds=0)


@bot.command(name="health")
async def health_prefix(ctx: commands.Context, usar_db: bool = True) -> None:
    """Health check: bot latency and database responsiveness (prefix variant).
    
    Args:
        ctx: Command context.
        usar_db: If True, include database query timing.
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    start = time.perf_counter()
    db_ms = None
    if usar_db and ctx.guild:
        db_start = time.perf_counter()
        await repositories.get_counter_values(ctx.guild.id, ctx.author.id)
        db_ms = (time.perf_counter() - db_start) * 1000
    total_ms = (time.perf_counter() - start) * 1000
    latency_ms = bot.latency * 1000
    description = f"Latencia gateway: {latency_ms:.0f}ms\nTempo total: {total_ms:.1f}ms"
    if db_ms is not None:
        description += f"\nSQLite: {db_ms:.1f}ms"
    embed = discord.Embed(
        title="Health check",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
        description=description,
    )
    await _send_transient(ctx, embed=embed, delay_seconds=0)


@bot.command(name="help")
async def help_prefix(ctx: commands.Context) -> None:
    """Display help menu (prefix variant).
    
    Args:
        ctx: Command context.
    """
    guild_config = await _ensure_prefix_ready(ctx, "utilities")
    if guild_config is None:
        return
    from app.commands.help import _build_help_embed

    embed = _build_help_embed(guild_config)
    await _send_transient(ctx, embed=embed, delay_seconds=0)
