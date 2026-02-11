"""
Migration System Commands

Allows tracking and approval of family/clan migrations from other servers.
"""

import discord
from discord import app_commands
from app.bot_instance import bot
from app.utils import (
    command_logger,
    safe_defer,
    can_manage_channels,
)
from app.commands.guard_helpers import get_ready_config
from app.commands.interaction_helpers import (
    ensure_guild_interaction,
)
from db.repositories import recruitment
from typing import Optional


# --- Views ---

class MigrationApprovalView(discord.ui.View):
    def __init__(self, migration_id: int):
        super().__init__(timeout=None)
        self.migration_id = migration_id

    @discord.ui.button(
        label="Aprovar",
        style=discord.ButtonStyle.success,
        custom_id="mig_approve",
        emoji="✅"
    )
    async def approve(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await _handle_migration_decision(interaction, self.migration_id, "approved")

    @discord.ui.button(
        label="Rejeitar",
        style=discord.ButtonStyle.danger,
        custom_id="mig_reject",
        emoji="❌"
    )
    async def reject(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await _handle_migration_decision(interaction, self.migration_id, "rejected")


async def _handle_migration_decision(interaction: discord.Interaction, migration_id: int, status: str):
    """Handle approval/rejection logic."""
    guild_config = await get_ready_config(interaction, "utilities") # Check permission context
    if not guild_config:
        return

    # Check staff permission (manage_channels as proxy for admin/mod+)
    if not can_manage_channels(interaction.user, guild_config):
        await interaction.response.send_message("❌ Sem permissão.", ephemeral=True)
        return

    migration = recruitment.get_migration(migration_id)
    if not migration:
        await interaction.response.send_message("❌ Migração não encontrada.", ephemeral=True)
        return

    if migration["status"] != "pending":
        await interaction.response.send_message(f"❌ Esta migração já foi {migration['status']}.", ephemeral=True)
        return

    recruitment.update_migration_status(migration_id, status, interaction.user.id)
    
    # Update Embed
    embed = interaction.message.embeds[0]
    if status == "approved":
        embed.color = discord.Color.green()
        embed.add_field(name="Status", value=f"✅ Aprovado por {interaction.user.mention}")
        
        # Notify Leader
        try:
            leader = interaction.guild.get_member(migration["leader_id"])
            if leader:
                await leader.send(
                    f"✅ Sua migração para a família **{migration['family_name']}** foi APROVADA!\n"
                    f"Bem-vindo(s) ao servidor!"
                )
        except Exception:
            pass
            
    else:
        embed.color = discord.Color.red()
        embed.add_field(name="Status", value=f"❌ Rejeitado por {interaction.user.mention}")
        
        # Notify Leader
        try:
            leader = interaction.guild.get_member(migration["leader_id"])
            if leader:
                await leader.send(
                    f"❌ Sua migração para a família **{migration['family_name']}** foi rejeitada."
                )
        except Exception:
            pass

    # Disable buttons
    for child in interaction.message.components[0].children:
        child.disabled = True
    
    await interaction.response.edit_message(embed=embed, view=None)


# --- Commands ---

@bot.tree.command(name="migracao", description="Sistema de Migração de Famílias/Clãs")
@app_commands.describe(
    acao="Ação a realizar",
    nome_familia="Nome da Família/Org (apenas para registrar)",
    membros="Quantidade de membros (apenas para registrar)",
    origem="Cidade/Servidor de origem (opcional)"
)
@app_commands.choices(acao=[
    app_commands.Choice(name="Registrar Migração", value="registrar"),
    app_commands.Choice(name="Ver Pendentes (Staff)", value="lista"),
])
@command_logger("migracao")
async def migracao(
    interaction: discord.Interaction,
    acao: str,
    nome_familia: Optional[str] = None,
    membros: Optional[int] = None,
    origem: Optional[str] = None
) -> None:
    """Migration command handler."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return

    if not await ensure_guild_interaction(interaction):
        return

    if acao == "registrar":
        if not nome_familia or not membros:
            await interaction.response.send_message(
                "❌ Para registrar, informe `nome_familia` e `membros`.",
                ephemeral=True
            )
            return
            
        await _register_migration(interaction, guild_config, nome_familia, membros, origem)
        
    elif acao == "lista":
        if not can_manage_channels(interaction.user, guild_config):
            await interaction.response.send_message("❌ Apenas staff pode ver lista.", ephemeral=True)
            return
        await _list_migrations(interaction)


async def _register_migration(
    interaction: discord.Interaction,
    guild_config,
    family_name: str,
    member_count: int,
    from_server: Optional[str]
):
    """Logic to register a new migration."""
    await safe_defer(interaction, ephemeral=True)

    mig_id = recruitment.create_migration(
        guild_id=interaction.guild.id,
        leader_id=interaction.user.id,
        family_name=family_name,
        member_count=member_count,
        from_server=from_server
    )

    # Log to staff channel
    log_channel_id = getattr(guild_config, "migration_log_channel_id", 0)
    log_channel = interaction.guild.get_channel(log_channel_id)

    if log_channel:
        embed = discord.Embed(
            title="🏳️ Nova Solicitação de Migração",
            description=f"Solicitado por {interaction.user.mention}",
            color=discord.Color.yellow()
        )
        embed.add_field(name="Família", value=family_name, inline=True)
        embed.add_field(name="Membros", value=str(member_count), inline=True)
        embed.add_field(name="Origem", value=from_server or "Não informado", inline=True)
        embed.set_footer(text=f"ID: {mig_id}")
        
        view = MigrationApprovalView(mig_id)
        await log_channel.send(embed=embed, view=view)
        
        await interaction.followup.send(
            f"✅ Solicitação de migração **#{mig_id}** enviada para análise!",
            ephemeral=True
        )
    else:
        await interaction.followup.send(
            f"✅ Solicitação **#{mig_id}** registrada, mas canal de logs não está configurado. Avise um staff.",
            ephemeral=True
        )


async def _list_migrations(interaction: discord.Interaction):
    """List pending migrations for staff."""
    pending = recruitment.get_pending_migrations(interaction.guild.id)
    if not pending:
        await interaction.response.send_message("Nenhuma migração pendente.", ephemeral=True)
        return

    embed = discord.Embed(title="Migrações Pendentes", color=discord.Color.blue())
    for p in pending[:10]: # Limit to 10
        embed.add_field(
            name=f"#{p['id']} - {p['family_name']}",
            value=f"Líder: <@{p['leader_id']}>\nMembros: {p['member_count']}\nOrigem: {p['from_server'] or '?'}",
            inline=False
        )
    
    await interaction.response.send_message(embed=embed, ephemeral=True)
