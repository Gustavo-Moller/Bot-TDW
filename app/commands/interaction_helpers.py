import discord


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
