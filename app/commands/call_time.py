import asyncio

import discord

from app import db
from app.bot_instance import bot
from app.discord_helpers import ensure_command_channel
from app.utils import command_logger, ensure_module_enabled, get_guild_config_for_interaction, safe_defer
from app.voice.time import format_duration


async def _send_timed_embed(interaction: discord.Interaction, embed: discord.Embed, seconds: int):
    msg = await interaction.followup.send(embed=embed, wait=True)
    await asyncio.sleep(max(0, int(seconds)))
    try:
        await msg.delete()
    except (discord.Forbidden, discord.NotFound):
        pass


@bot.tree.command(name="tempo-call", description="Ver seu tempo acumulado em call")
@command_logger("tempo-call")
async def tempo_call(interaction: discord.Interaction):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "utilities", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    await safe_defer(interaction)
    if interaction.guild is None or interaction.user is None:
        await interaction.followup.send("Comando disponivel apenas em servidor.", ephemeral=True)
        return

    total_seconds = await db.get_voice_time_total(interaction.guild.id, interaction.user.id)
    total_text = format_duration(total_seconds)
    min_seconds = int(getattr(guild_config, "voice_call_min_seconds", 0) or 0)
    min_minutes = max(0, int(min_seconds // 60))

    embed = discord.Embed(
        title="Tempo em call",
        color=discord.Color.blue(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=interaction.user.mention, inline=False)
    embed.add_field(name="Total acumulado", value=total_text, inline=False)
    embed.set_footer(text=f"Conta apenas sessoes >= {min_minutes} min.")
    delete_seconds = int(getattr(guild_config, "call_time_delete_seconds", 0) or 0)
    await _send_timed_embed(interaction, embed, delete_seconds)


@bot.tree.command(name="top-call", description="Top 5 tempo em call")
@command_logger("top-call")
async def top_call(interaction: discord.Interaction):
    guild_config = await get_guild_config_for_interaction(interaction)
    if not await ensure_module_enabled(interaction, "utilities", guild_config):
        return
    if not await ensure_command_channel(interaction, guild_config):
        return
    await safe_defer(interaction)
    if interaction.guild is None:
        await interaction.followup.send("Comando disponivel apenas em servidor.", ephemeral=True)
        return

    rows = await db.get_top_voice_time(interaction.guild.id, limit=5)
    if not rows:
        await interaction.followup.send("Ainda nao ha dados de tempo em call.")
        return

    lines = []
    for idx, (user_id, total_seconds) in enumerate(rows, start=1):
        member = interaction.guild.get_member(int(user_id))
        user_text = member.mention if member else f"<@{user_id}>"
        lines.append(f"{idx}. {user_text} - {format_duration(int(total_seconds))}")

    embed = discord.Embed(
        title="Top 5 tempo em call",
        color=discord.Color.purple(),
        description="\n".join(lines),
        timestamp=discord.utils.utcnow(),
    )
    delete_seconds = int(getattr(guild_config, "top_call_delete_seconds", 0) or 0)
    await _send_timed_embed(interaction, embed, delete_seconds)
