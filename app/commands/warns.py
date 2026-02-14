import logging
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands

from app.bot_instance import bot
from app.commands.moderation_helpers import build_embed, has_command_role
from app.discord_helpers import LOGS_WARN, ensure_log_channel
from db import repositories

logger = logging.getLogger(__name__)


async def _send_warn_log(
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
        log_channel = await ensure_log_channel(
            interaction.guild,
            LOGS_WARN,
            guild_config=guild_config,
        )
        if log_channel is None:
            return
        embed = discord.Embed(title=title, color=color, timestamp=discord.utils.utcnow())
        for name, value, inline in fields:
            embed.add_field(name=name, value=value, inline=inline)
        await log_channel.send(embed=embed)
    except Exception:
        logger.exception("Falha ao enviar log de warn guild_id=%s", interaction.guild_id)


@app_commands.command(name="warn", description="Aplica um aviso a um usuario")
@app_commands.describe(user="Usuario", reason="Motivo do aviso")
async def warn(interaction: discord.Interaction, user: discord.User, reason: str):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):
        await interaction.followup.send(
            "Voce nao tem permissao para usar este comando.", ephemeral=True
        )
        return

    warn_id, warn_count = repositories.add_warn(
        interaction.guild_id, user.id, interaction.user.id, reason
    )

    warn_limit = int(getattr(guild_config, "warn_limit", 3) or 3)
    warn_action = str(getattr(guild_config, "warn_action", "timeout") or "timeout").lower()
    punishment_msg = ""

    if warn_count >= warn_limit:
        punishment_applied = False
        try:
            if warn_action == "kick":
                await interaction.guild.kick(user, reason=f"Atingiu limite de {warn_limit} avisos")
                punishment_msg = (
                    f"\n**Punicao Automatica:** Kick aplicado (Limite {warn_limit} atingido)"
                )
                punishment_applied = True
            elif warn_action == "ban":
                await interaction.guild.ban(user, reason=f"Atingiu limite de {warn_limit} avisos")
                punishment_msg = (
                    f"\n**Punicao Automatica:** Ban aplicado (Limite {warn_limit} atingido)"
                )
                punishment_applied = True
            elif warn_action == "timeout":
                until_dt = datetime.now(timezone.utc) + timedelta(days=1)
                member = interaction.guild.get_member(user.id)
                if member is not None:
                    await member.timeout(until_dt, reason=f"Atingiu limite de {warn_limit} avisos")
                    punishment_msg = (
                        "\n**Punicao Automatica:** Timeout (24h) aplicado "
                        f"(Limite {warn_limit} atingido)"
                    )
                    punishment_applied = True

            if punishment_applied:
                pass

        except (discord.Forbidden, discord.HTTPException) as exc:
            punishment_msg = f"\n**Falha na Punicao Automatica:** {warn_action} (Erro: {exc})"

    dm_status = " (DM enviada)"
    try:
        dm_embed = build_embed(
            title=f"Voce recebeu um aviso em {interaction.guild.name}",
            color=discord.Color.orange(),
            fields=[
                ("Motivo", reason),
                ("Admin", interaction.user.mention),
                ("Total de Avisos", f"{warn_count}/{warn_limit}"),
                ("Data", discord.utils.format_dt(discord.utils.utcnow())),
            ],
        )
        if punishment_msg:
            dm_embed.add_field(
                name="Punicao Automatica",
                value=punishment_msg.strip(),
                inline=False,
            )

        await user.send(embed=dm_embed)
    except (discord.Forbidden, discord.HTTPException):
        dm_status = " (DM bloqueada)"

    embed = build_embed(
        title="Aviso Aplicado",
        color=discord.Color.orange(),
        fields=[
            ("Usuario", f"{user.mention} ({user.id})"),
            ("Motivo", reason),
            ("ID do Aviso", str(warn_id)),
            ("Contagem", f"{warn_count}/{warn_limit}"),
            ("Status", f"Registrado{dm_status}{punishment_msg}"),
        ],
    )
    await interaction.followup.send(embed=embed)

    await _send_warn_log(
        interaction,
        guild_config,
        title="Warn Registrado",
        color=discord.Color.orange(),
        fields=[
            ("Usuario", f"{user.mention} ({user.id})", False),
            ("Moderador", f"{interaction.user.mention} ({interaction.user.id})", False),
            ("Motivo", str(reason or "Nao informado"), False),
            ("ID do Aviso", str(warn_id), True),
            ("Contagem", f"{warn_count}/{warn_limit}", True),
            (
                "Status",
                f"Registrado{dm_status}{punishment_msg}".replace("\n", " ").strip(),
                False,
            ),
        ],
    )


@app_commands.command(name="warns", description="Lista os avisos de um usuario")
@app_commands.describe(user="Usuario")
async def list_warns(interaction: discord.Interaction, user: discord.User):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):
        await interaction.followup.send("Voce nao tem permissao.", ephemeral=True)
        return

    warns = repositories.list_warns(interaction.guild_id, user.id, limit=20)

    if not warns:
        await interaction.followup.send(
            f"{user.mention} nao possui avisos.", ephemeral=True
        )
        return

    embed = discord.Embed(
        title=f"Avisos de {user.name}",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )

    for w in warns:
        try:
            dt = datetime.fromtimestamp(float(w["created_at"]), tz=timezone.utc)
            date_str = discord.utils.format_dt(dt, "R")
        except Exception:
            date_str = "Data invalida"

        embed.add_field(
            name=f"ID: {w['id']} | Admin: <@{w['admin_id']}>",
            value=f"**Motivo:** {w['reason']}\n**Data:** {date_str}",
            inline=False,
        )

    await interaction.followup.send(embed=embed)


@app_commands.command(name="unwarn", description="Remove um aviso especifico por ID")
@app_commands.describe(warn_id="ID do aviso")
async def unwarn(interaction: discord.Interaction, warn_id: int):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):
        await interaction.followup.send("Voce nao tem permissao.", ephemeral=True)
        return

    success = repositories.remove_warn(warn_id, interaction.guild_id)

    if success:
        await interaction.followup.send(
            f"Aviso **#{warn_id}** removido com sucesso.", ephemeral=True
        )
        await _send_warn_log(
            interaction,
            guild_config,
            title="Warn Removido",
            color=discord.Color.green(),
            fields=[
                ("ID do Aviso", str(warn_id), True),
                ("Moderador", f"{interaction.user.mention} ({interaction.user.id})", False),
            ],
        )
    else:
        await interaction.followup.send(
            f"Aviso **#{warn_id}** nao encontrado.", ephemeral=True
        )


@app_commands.command(name="clearwarns", description="Limpa TODOS os avisos de um usuario")
@app_commands.describe(user="Usuario")
async def clearwarns(interaction: discord.Interaction, user: discord.User):
    await interaction.response.defer(ephemeral=True)
    guild_config = await repositories.get_guild_config(interaction.guild_id)

    if not has_command_role(interaction.user, guild_config, "warn"):
        await interaction.followup.send("Voce nao tem permissao.", ephemeral=True)
        return

    count = repositories.clear_warns(interaction.guild_id, user.id)

    await interaction.followup.send(
        f"Foram removidos **{count}** avisos de {user.mention}.", ephemeral=True
    )

    await _send_warn_log(
        interaction,
        guild_config,
        title="Warns Limpos",
        color=discord.Color.green(),
        fields=[
            ("Usuario", f"{user.mention} ({user.id})", False),
            ("Quantidade removida", str(count), True),
            ("Moderador", f"{interaction.user.mention} ({interaction.user.id})", False),
        ],
    )


bot.tree.add_command(warn)
bot.tree.add_command(list_warns)
bot.tree.add_command(unwarn)
bot.tree.add_command(clearwarns)
