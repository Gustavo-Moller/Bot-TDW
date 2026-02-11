import discord
from discord import app_commands
import logging

from app.bot_instance import bot
from db import repositories
from app.commands.moderation_helpers import has_command_role, build_embed

logger = logging.getLogger(__name__)


class BlacklistGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="blacklist", description="Sistema de blacklist")

    @app_commands.command(name="add", description="Adiciona um usuário à blacklist (e bane)")
    @app_commands.describe(user="Usuário ou ID", reason="Motivo da blacklist")
    async def add(
        self, interaction: discord.Interaction, user: discord.User, reason: str = "Sem motivo"
    ):
        await interaction.response.defer(ephemeral=True)
        guild_config = await repositories.get_guild_config(interaction.guild_id)

        if not has_command_role(interaction.user, guild_config, "blacklist"):
            await interaction.followup.send(
                "Você não tem permissão para usar este comando.", ephemeral=True
            )
            return

        repositories.add_blacklist(
            interaction.guild_id, user.id, reason, interaction.user.id
        )

        # Tenta banir se estiver no servidor
        ban_msg = "e banido do servidor"
        try:
            await interaction.guild.ban(user, reason=f"Blacklist: {reason}")
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            ban_msg = "(mas não foi possível banir no Discord)"

        embed = build_embed(
            title="Usuário adicionado à Blacklist",
            color=discord.Color.red(),
            fields=[
                ("Usuário", f"{user.mention} ({user.id})"),
                ("Motivo", reason),
                ("Admin", interaction.user.mention),
                ("Status", f"Registrado na blacklist {ban_msg}"),
            ],
        )
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="remove", description="Remove um usuário da blacklist")
    async def remove(self, interaction: discord.Interaction, user: discord.User):
        await interaction.response.defer(ephemeral=True)
        guild_config = await repositories.get_guild_config(interaction.guild_id)

        if not has_command_role(interaction.user, guild_config, "blacklist"):
            await interaction.followup.send("Você não tem permissão.", ephemeral=True)
            return

        repositories.remove_blacklist(interaction.guild_id, user.id)

        # Tenta desbanir
        unban_msg = "e desbanido"
        try:
            await interaction.guild.unban(user, reason="Removido da blacklist")
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            unban_msg = "(mas não foi possível desbanir)"

        embed = build_embed(
            title="Usuário removido da Blacklist",
            color=discord.Color.green(),
            fields=[
                ("Usuário", f"{user.mention} ({user.id})"),
                ("Admin", interaction.user.mention),
                ("Status", f"Removido da blacklist {unban_msg}"),
            ],
        )
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="list", description="Lista usuários na blacklist")
    async def list_users(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild_config = await repositories.get_guild_config(interaction.guild_id)

        if not has_command_role(interaction.user, guild_config, "blacklist"):
            await interaction.followup.send("Você não tem permissão.", ephemeral=True)
            return

        blacklisted = repositories.list_blacklist(interaction.guild_id)

        if not blacklisted:
            await interaction.followup.send(
                "Nenhum usuário na blacklist.", ephemeral=True
            )
            return

        lines = []
        for entry in blacklisted:
            user_id = entry["user_id"]
            reason = entry["reason"]
            lines.append(f"<@{user_id}> (`{user_id}`): {reason}")

        description = "\n".join(lines)
        if len(description) > 4000:
            description = description[:4000] + "... (lista truncada)"

        embed = discord.Embed(
            title=f"Blacklist ({len(blacklisted)} usuários)",
            description=description,
            color=discord.Color.dark_red(),
        )
        await interaction.followup.send(embed=embed)


bot.tree.add_command(BlacklistGroup())
