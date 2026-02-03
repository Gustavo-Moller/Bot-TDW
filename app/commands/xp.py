import discord
from discord import app_commands

from app import db
from app.bot_instance import bot
from app.commands.interaction_helpers import (
    ensure_guild_interaction,
    resolve_member,
    send_public_followup,
)
from app.commands.guard_helpers import get_ready_config
from app.utils import (
    can_manage_messages,
    command_logger,
    safe_defer,
)
from app.voice.time import is_voice_countable
from app.xp.levels import level_from_xp, xp_progress


async def _voice_bonus_xp(member: discord.Member, guild_config) -> int:
    if not (member.voice and is_voice_countable(member.voice)):
        return 0
    start = await db.get_voice_session(member.guild.id, member.id)
    if start is None:
        return 0
    elapsed = int(discord.utils.utcnow().timestamp() - start)
    min_seconds = int(getattr(guild_config, "voice_call_min_seconds", 0) or 0)
    if elapsed < max(0, min_seconds):
        return 0
    points_per_hour = int(getattr(guild_config, "xp_voice_points_per_hour", 0) or 0)
    hours = max(0, elapsed // 3600)
    if points_per_hour <= 0 or hours <= 0:
        return 0
    return hours * points_per_hour


def _build_rank_embed(member: discord.Member, total_xp: int, bonus_xp: int) -> discord.Embed:
    total_xp_display = total_xp + bonus_xp
    level, _, next_level_xp = xp_progress(total_xp_display)
    remaining = max(0, next_level_xp - total_xp_display)
    embed = discord.Embed(
        title="Rank de XP",
        color=member.top_role.color if member.top_role else discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.set_author(name=str(member), icon_url=member.display_avatar.url)
    embed.add_field(name="Usuario", value=member.mention, inline=True)
    embed.add_field(name="Nivel", value=str(level), inline=True)
    embed.add_field(name="XP total", value=str(total_xp_display), inline=True)
    if bonus_xp:
        embed.add_field(name="XP em call (tempo real)", value=str(bonus_xp), inline=True)
    embed.add_field(
        name="Proximo nivel",
        value=f"{total_xp_display}/{next_level_xp} (faltam {remaining})",
        inline=False,
    )
    return embed


def _build_top_xp_embed(lines: list[str]) -> discord.Embed:
    return discord.Embed(
        title="Top XP",
        description="\n".join(lines),
        color=discord.Color.gold(),
        timestamp=discord.utils.utcnow(),
    )


@bot.tree.command(name="rank", description="Mostrar seu rank de XP")
@app_commands.describe(usuario="Usuario opcional")
@command_logger("rank")
async def rank(interaction: discord.Interaction, usuario: discord.Member | None = None):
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

    total_xp = await db.get_xp_total(interaction.guild.id, member.id)
    bonus_xp = await _voice_bonus_xp(member, guild_config)
    embed = _build_rank_embed(member, total_xp, bonus_xp)
    await send_public_followup(interaction, guild_config, embed=embed)


@bot.tree.command(name="top-xp", description="Mostrar top XP do servidor")
@command_logger("top-xp")
async def top_xp(interaction: discord.Interaction):
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction)
    if not await ensure_guild_interaction(interaction):
        return

    rows = await db.get_top_xp(interaction.guild.id, limit=10)
    if not rows:
        await interaction.followup.send("Ainda nao ha XP registrado.", ephemeral=True)
        return

    lines = []
    for idx, (user_id, total_xp) in enumerate(rows, start=1):
        member = interaction.guild.get_member(int(user_id))
        mention = member.mention if member else f"<@{user_id}>"
        level = level_from_xp(int(total_xp))
        lines.append(f"**{idx}.** {mention} — {int(total_xp)} XP (Nv {level})")

    embed = _build_top_xp_embed(lines)
    await send_public_followup(interaction, guild_config, embed=embed)


@bot.tree.command(name="reset-xp", description="Resetar XP de um usuario")
@app_commands.describe(usuario="Usuario a resetar (opcional)")
@command_logger("reset-xp")
async def reset_xp(interaction: discord.Interaction, usuario: discord.Member | None = None):
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(interaction.user, guild_config):
        await interaction.response.send_message(
            "Sem permissao para resetar XP.", ephemeral=True
        )
        return
    await safe_defer(interaction)
    if not await ensure_guild_interaction(interaction):
        return

    target = resolve_member(interaction, usuario)
    if target is None:
        await interaction.followup.send("Nao consegui carregar este usuario.", ephemeral=True)
        return

    await db.reset_xp(interaction.guild.id, target.id)
    await send_public_followup(interaction, guild_config, content=f"XP de {target.mention} resetado.")
