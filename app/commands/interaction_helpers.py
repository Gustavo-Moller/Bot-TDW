import asyncio

import discord

import config


async def ensure_guild_interaction(
    interaction: discord.Interaction,
    message: str = "Comando disponivel apenas em servidor.",
) -> bool:
    if interaction.guild is not None:
        return True
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)
    return False


def resolve_member(
    interaction: discord.Interaction, usuario: discord.Member | None
) -> discord.Member | None:
    member = usuario or interaction.user
    return member if isinstance(member, discord.Member) else None


def _get_command_delete_seconds(guild_config) -> int:
    default_seconds = int(getattr(config, "DEFAULT_COMMAND_DELETE_SECONDS", 0) or 0)
    if guild_config is None:
        return max(0, default_seconds)
    value = int(getattr(guild_config, "command_delete_seconds", default_seconds) or 0)
    return max(0, value)


async def send_public_followup(
    interaction: discord.Interaction,
    guild_config,
    *,
    content: str | None = None,
    embed: discord.Embed | None = None,
) -> None:
    msg = await interaction.followup.send(content=content, embed=embed, wait=True)
    delete_seconds = _get_command_delete_seconds(guild_config)
    if delete_seconds <= 0:
        return
    await asyncio.sleep(delete_seconds)
    try:
        await msg.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return
