"""
Suggestion system.
"""

import time
from datetime import datetime

import discord
from discord import app_commands

from app.bot_instance import bot
from app.commands.guard_helpers import get_ready_config
from app.commands.interaction_helpers import ensure_guild_interaction
from app.discord_helpers import LOGS_SUGESTOES, ensure_log_channel
from app.utils import can_manage_messages, command_logger, safe_defer
from db.repositories import suggestions as suggestions_repo

STATUS_COLORS = {
    "open": discord.Color.gold(),
    "approved": discord.Color.green(),
    "rejected": discord.Color.red(),
}

STATUS_LABELS = {
    "open": "Aberta",
    "approved": "Aprovada",
    "rejected": "Rejeitada",
}


def _build_suggestion_embed(
    *,
    suggestion_id: int,
    author: discord.Member | discord.User | None,
    content: str,
    status: str,
    upvotes: int,
    downvotes: int,
    created_at: float,
) -> discord.Embed:
    color = STATUS_COLORS.get(status, discord.Color.gold())
    label = STATUS_LABELS.get(status, "Aberta")

    embed = discord.Embed(
        title=f"Sugestao #{suggestion_id}",
        description=content,
        color=color,
        timestamp=datetime.fromtimestamp(created_at),
    )
    if author:
        embed.set_author(name=str(author), icon_url=author.display_avatar.url)
    embed.add_field(name="A favor", value=str(upvotes), inline=True)
    embed.add_field(name="Contra", value=str(downvotes), inline=True)
    embed.add_field(name="Status", value=label, inline=True)
    embed.set_footer(text=f"ID: {suggestion_id}")
    return embed


async def _send_suggestion_log(
    interaction: discord.Interaction,
    guild_config,
    *,
    title: str,
    color: discord.Color,
    fields: list[tuple[str, str, bool]],
) -> None:
    try:
        if interaction.guild is None:
            return
        channel = await ensure_log_channel(
            interaction.guild,
            LOGS_SUGESTOES,
            guild_config=guild_config,
        )
        if channel is None:
            return
        embed = discord.Embed(title=title, color=color, timestamp=discord.utils.utcnow())
        for name, value, inline in fields:
            embed.add_field(name=name, value=value, inline=inline)
        await channel.send(embed=embed)
    except Exception:
        pass


class SuggestionVoteView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def _handle_vote(self, interaction: discord.Interaction, vote_value: int) -> None:
        if interaction.message is None:
            await interaction.response.send_message("Erro interno.", ephemeral=True)
            return

        suggestion = suggestions_repo.get_suggestion_by_message(interaction.message.id)
        if not suggestion:
            await interaction.response.send_message("Sugestao nao encontrada.", ephemeral=True)
            return

        sid = suggestion["id"]
        gid = suggestion["guild_id"]
        uid = interaction.user.id

        current_vote = suggestions_repo.get_user_vote(sid, gid, uid)
        if current_vote == vote_value:
            upvotes, downvotes = suggestions_repo.remove_vote(sid, gid, uid)
        else:
            upvotes, downvotes = suggestions_repo.add_vote(sid, gid, uid, vote_value)

        author = interaction.guild.get_member(suggestion["user_id"]) if interaction.guild else None
        embed = _build_suggestion_embed(
            suggestion_id=sid,
            author=author,
            content=suggestion["content"],
            status=suggestion["status"],
            upvotes=upvotes,
            downvotes=downvotes,
            created_at=suggestion["created_at"],
        )
        await interaction.response.edit_message(embed=embed)

    @discord.ui.button(label="👍", style=discord.ButtonStyle.green, custom_id="suggestion_upvote")
    async def upvote(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._handle_vote(interaction, 1)

    @discord.ui.button(label="👎", style=discord.ButtonStyle.red, custom_id="suggestion_downvote")
    async def downvote(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self._handle_vote(interaction, -1)


@bot.tree.command(name="sugestao", description="Enviar uma sugestao para o servidor")
@app_commands.describe(texto="Sua sugestao")
@command_logger("sugestao")
async def sugestao(interaction: discord.Interaction, texto: str) -> None:
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction, ephemeral=True)
    if not await ensure_guild_interaction(interaction):
        return

    channel_id = int(getattr(guild_config, "suggestion_channel_id", 0) or 0)
    if not channel_id:
        await interaction.followup.send(
            "Nenhum canal de sugestoes configurado. Peca a um admin para configurar.",
            ephemeral=True,
        )
        return

    channel = interaction.guild.get_channel(channel_id)
    if channel is None:
        await interaction.followup.send("Canal de sugestoes nao encontrado.", ephemeral=True)
        return

    if len(texto) > 2000:
        await interaction.followup.send("Sugestao muito longa (maximo 2000 caracteres).", ephemeral=True)
        return

    suggestion_id = suggestions_repo.create_suggestion(
        guild_id=interaction.guild.id,
        user_id=interaction.user.id,
        content=texto,
    )

    embed = _build_suggestion_embed(
        suggestion_id=suggestion_id,
        author=interaction.user,
        content=texto,
        status="open",
        upvotes=0,
        downvotes=0,
        created_at=time.time(),
    )

    view = SuggestionVoteView()
    msg = await channel.send(embed=embed, view=view)
    suggestions_repo.set_suggestion_message(suggestion_id, msg.id, channel.id)

    await interaction.followup.send(
        f"Sugestao **#{suggestion_id}** enviada com sucesso!",
        ephemeral=True,
    )

    await _send_suggestion_log(
        interaction,
        guild_config,
        title="Sugestao Registrada",
        color=discord.Color.gold(),
        fields=[
            ("ID", str(suggestion_id), True),
            ("Autor", f"{interaction.user.mention} ({interaction.user.id})", False),
            ("Canal", f"<#{channel.id}>", True),
            ("Conteudo", str(texto or "-"), False),
        ],
    )


@bot.tree.command(name="sugestao-status", description="Aprovar ou rejeitar uma sugestao")
@app_commands.describe(id="ID da sugestao", status="Novo status")
@app_commands.choices(
    status=[
        app_commands.Choice(name="Aprovar", value="approved"),
        app_commands.Choice(name="Rejeitar", value="rejected"),
        app_commands.Choice(name="Reabrir", value="open"),
    ]
)
@command_logger("sugestao-status")
async def sugestao_status(
    interaction: discord.Interaction,
    id: int,
    status: app_commands.Choice[str],
) -> None:
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(interaction.user, guild_config):
        await interaction.response.send_message(
            "Sem permissao para gerenciar sugestoes.", ephemeral=True
        )
        return
    await safe_defer(interaction, ephemeral=True)
    if not await ensure_guild_interaction(interaction):
        return

    suggestion = suggestions_repo.get_suggestion(id, interaction.guild.id)
    if not suggestion:
        await interaction.followup.send(f"Sugestao **#{id}** nao encontrada.", ephemeral=True)
        return

    success = suggestions_repo.update_suggestion_status(id, interaction.guild.id, status.value)
    if not success:
        await interaction.followup.send("Erro ao atualizar status.", ephemeral=True)
        return

    if suggestion["message_id"] and suggestion["channel_id"]:
        try:
            channel = interaction.guild.get_channel(suggestion["channel_id"])
            if channel:
                msg = await channel.fetch_message(suggestion["message_id"])
                upvotes, downvotes = suggestions_repo.get_vote_counts(id)
                author = interaction.guild.get_member(suggestion["user_id"])
                embed = _build_suggestion_embed(
                    suggestion_id=id,
                    author=author,
                    content=suggestion["content"],
                    status=status.value,
                    upvotes=upvotes,
                    downvotes=downvotes,
                    created_at=suggestion["created_at"],
                )
                await msg.edit(embed=embed)
        except Exception:
            pass

    status_label = STATUS_LABELS.get(status.value, status.value)
    await interaction.followup.send(
        f"Sugestao **#{id}** atualizada para: {status_label}",
        ephemeral=True,
    )

    await _send_suggestion_log(
        interaction,
        guild_config,
        title="Sugestao Atualizada",
        color=STATUS_COLORS.get(status.value, discord.Color.gold()),
        fields=[
            ("ID", str(id), True),
            ("Status", status_label, True),
            ("Moderador", f"{interaction.user.mention} ({interaction.user.id})", False),
            ("Autor", f"<@{suggestion['user_id']}> ({suggestion['user_id']})", False),
            ("Conteudo", str(suggestion.get("content") or "-"), False),
        ],
    )
