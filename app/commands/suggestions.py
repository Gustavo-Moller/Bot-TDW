"""
Suggestion System

Members can submit suggestions that are posted as embeds with voting buttons.
Staff can approve or reject suggestions, changing the embed color.
"""

from typing import Optional
from datetime import datetime

import discord
from discord import app_commands

from app.bot_instance import bot
from app.commands.interaction_helpers import (
    ensure_guild_interaction,
    send_public_followup,
)
from app.commands.guard_helpers import get_ready_config
from app.utils import (
    can_manage_messages,
    command_logger,
    safe_defer,
)
from db.repositories import suggestions as suggestions_repo


# ── Colors ────────────────────────────────────────────────────────────────

STATUS_COLORS = {
    "open": discord.Color.gold(),
    "approved": discord.Color.green(),
    "rejected": discord.Color.red(),
}

STATUS_LABELS = {
    "open": "🟡 Aberta",
    "approved": "🟢 Aprovada",
    "rejected": "🔴 Rejeitada",
}


# ── Embed builder ─────────────────────────────────────────────────────────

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
    """Build the suggestion embed."""
    color = STATUS_COLORS.get(status, discord.Color.gold())
    label = STATUS_LABELS.get(status, "🟡 Aberta")

    embed = discord.Embed(
        title=f"Sugestão #{suggestion_id}",
        description=content,
        color=color,
        timestamp=datetime.fromtimestamp(created_at),
    )
    if author:
        embed.set_author(name=str(author), icon_url=author.display_avatar.url)
    embed.add_field(name="👍 A favor", value=str(upvotes), inline=True)
    embed.add_field(name="👎 Contra", value=str(downvotes), inline=True)
    embed.add_field(name="Status", value=label, inline=True)
    embed.set_footer(text=f"ID: {suggestion_id}")
    return embed


# ── Vote View ─────────────────────────────────────────────────────────────

class SuggestionVoteView(discord.ui.View):
    """Persistent view with upvote/downvote buttons."""

    def __init__(self):
        super().__init__(timeout=None)

    async def _handle_vote(
        self,
        interaction: discord.Interaction,
        vote_value: int,
    ) -> None:
        """Handle a vote button press."""
        if interaction.message is None:
            await interaction.response.send_message(
                "Erro interno.", ephemeral=True
            )
            return

        suggestion = suggestions_repo.get_suggestion_by_message(
            interaction.message.id
        )
        if not suggestion:
            await interaction.response.send_message(
                "Sugestão não encontrada.", ephemeral=True
            )
            return

        sid = suggestion["id"]
        gid = suggestion["guild_id"]
        uid = interaction.user.id

        # Check if user already voted the same way — toggle off
        current_vote = suggestions_repo.get_user_vote(sid, gid, uid)
        if current_vote == vote_value:
            upvotes, downvotes = suggestions_repo.remove_vote(sid, gid, uid)
        else:
            upvotes, downvotes = suggestions_repo.add_vote(sid, gid, uid, vote_value)

        # Rebuild embed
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

    @discord.ui.button(
        label="👍",
        style=discord.ButtonStyle.green,
        custom_id="suggestion_upvote",
    )
    async def upvote(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """Upvote button."""
        await self._handle_vote(interaction, 1)

    @discord.ui.button(
        label="👎",
        style=discord.ButtonStyle.red,
        custom_id="suggestion_downvote",
    )
    async def downvote(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """Downvote button."""
        await self._handle_vote(interaction, -1)


# ── Commands ──────────────────────────────────────────────────────────────

@bot.tree.command(name="sugestao", description="Enviar uma sugestão para o servidor")
@app_commands.describe(texto="Sua sugestão")
@command_logger("sugestao")
async def sugestao(interaction: discord.Interaction, texto: str) -> None:
    """Submit a suggestion."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    await safe_defer(interaction, ephemeral=True)
    if not await ensure_guild_interaction(interaction):
        return

    channel_id = int(getattr(guild_config, "suggestion_channel_id", 0) or 0)
    if not channel_id:
        await interaction.followup.send(
            "❌ Nenhum canal de sugestões configurado. Peça a um admin para configurar.",
            ephemeral=True,
        )
        return

    channel = interaction.guild.get_channel(channel_id)
    if channel is None:
        await interaction.followup.send(
            "❌ Canal de sugestões não encontrado.",
            ephemeral=True,
        )
        return

    if len(texto) > 2000:
        await interaction.followup.send(
            "❌ Sugestão muito longa (máximo 2000 caracteres).",
            ephemeral=True,
        )
        return

    # Create in DB
    suggestion_id = suggestions_repo.create_suggestion(
        guild_id=interaction.guild.id,
        user_id=interaction.user.id,
        content=texto,
    )

    # Build embed
    import time
    embed = _build_suggestion_embed(
        suggestion_id=suggestion_id,
        author=interaction.user,
        content=texto,
        status="open",
        upvotes=0,
        downvotes=0,
        created_at=time.time(),
    )

    # Send to suggestion channel
    view = SuggestionVoteView()
    msg = await channel.send(embed=embed, view=view)

    # Store message ID for later updates
    suggestions_repo.set_suggestion_message(suggestion_id, msg.id, channel.id)

    await interaction.followup.send(
        f"✅ Sugestão **#{suggestion_id}** enviada com sucesso!",
        ephemeral=True,
    )


@bot.tree.command(
    name="sugestao-status",
    description="Aprovar ou rejeitar uma sugestão",
)
@app_commands.describe(
    id="ID da sugestão",
    status="Novo status",
)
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
    """Update suggestion status (staff only)."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(interaction.user, guild_config):
        await interaction.response.send_message(
            "❌ Sem permissão para gerenciar sugestões.", ephemeral=True
        )
        return
    await safe_defer(interaction, ephemeral=True)
    if not await ensure_guild_interaction(interaction):
        return

    suggestion = suggestions_repo.get_suggestion(id, interaction.guild.id)
    if not suggestion:
        await interaction.followup.send(
            f"❌ Sugestão **#{id}** não encontrada.", ephemeral=True
        )
        return

    success = suggestions_repo.update_suggestion_status(
        id, interaction.guild.id, status.value
    )
    if not success:
        await interaction.followup.send(
            "❌ Erro ao atualizar status.", ephemeral=True
        )
        return

    # Update the embed in the channel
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
            pass  # Message may have been deleted

    status_label = STATUS_LABELS.get(status.value, status.value)
    await interaction.followup.send(
        f"✅ Sugestão **#{id}** atualizada para: {status_label}",
        ephemeral=True,
    )
