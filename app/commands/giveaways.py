"""
Giveaway System

Staff can create timed giveaways with a participation button.
Winners are automatically selected when the timer expires.
"""

import asyncio
import re
import logging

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
from db.repositories import giveaways as giveaways_repo


logger = logging.getLogger("bot.giveaways")

#  Duration parsing 

_DURATION_RE = re.compile(
    r"(?:(\d+)\s*d(?:ias?)?)?\s*"
    r"(?:(\d+)\s*h(?:oras?)?)?\s*"
    r"(?:(\d+)\s*m(?:in(?:utos?)?)?)?",
    re.IGNORECASE,
)


def _parse_duration(text: str) -> int | None:
    """Parse duration string to seconds. Returns None if invalid.
    
    Supports: 1d, 2h, 30m, 1d2h30m, 1h30m, etc.
    """
    text = text.strip()
    m = _DURATION_RE.fullmatch(text)
    if not m:
        return None
    days = int(m.group(1) or 0)
    hours = int(m.group(2) or 0)
    minutes = int(m.group(3) or 0)
    total = (days * 86400) + (hours * 3600) + (minutes * 60)
    if total <= 0:
        return None
    if total > 30 * 86400:  # Max 30 days
        return None
    return total


def _format_duration(seconds: float) -> str:
    """Format seconds into a human-readable duration."""
    seconds = max(0, int(seconds))
    if seconds <= 0:
        return "agora"
    parts = []
    days = seconds // 86400
    if days:
        parts.append(f"{days}d")
    hours = (seconds % 86400) // 3600
    if hours:
        parts.append(f"{hours}h")
    minutes = (seconds % 3600) // 60
    if minutes:
        parts.append(f"{minutes}m")
    if not parts:
        secs = seconds % 60
        parts.append(f"{secs}s")
    return " ".join(parts)


def _extract_giveaway_id_from_message(message: discord.Message | None) -> int:
    """Fallback para resolver ID quando lookup por message_id falhar."""
    if message is None:
        return 0
    embed = (message.embeds or [None])[0]
    if embed is None:
        return 0
    footer_text = str(getattr(getattr(embed, "footer", None), "text", "") or "").strip()
    match = re.search(r"\bID:\s*(\d+)\b", footer_text, flags=re.IGNORECASE)
    if match:
        return int(match.group(1))
    title = str(getattr(embed, "title", "") or "").strip()
    match = re.search(r"#(\d+)", title)
    if match:
        return int(match.group(1))
    description = str(getattr(embed, "description", "") or "").strip()
    match = re.search(r"\bID:\s*(\d+)\b", description, flags=re.IGNORECASE)
    if match:
        return int(match.group(1))
    for field in list(getattr(embed, "fields", []) or []):
        haystack = f"{getattr(field, 'name', '')} {getattr(field, 'value', '')}"
        match = re.search(r"\bID:\s*(\d+)\b", str(haystack), flags=re.IGNORECASE)
        if match:
            return int(match.group(1))
    return 0


def _extract_prize_from_message(message: discord.Message | None) -> str:
    if message is None:
        return "Sorteio"
    embed = (message.embeds or [None])[0]
    if embed is None:
        return "Sorteio"
    for field in list(getattr(embed, "fields", []) or []):
        name = str(getattr(field, "name", "") or "").lower()
        if any(token in name for token in ("prêmio", "premio", "prize")):
            value = str(getattr(field, "value", "") or "").strip()
            if value:
                return value[:500]
    return "Sorteio"


def _extract_ends_at_from_message(message: discord.Message | None) -> float | None:
    if message is None:
        return None
    embed = (message.embeds or [None])[0]
    if embed is None:
        return None
    import time
    now_ts = time.time()
    for field in list(getattr(embed, "fields", []) or []):
        raw = f"{getattr(field, 'name', '')} {getattr(field, 'value', '')}"
        m = re.search(r"<t:(\d+):[RrTtDdFf]>", str(raw))
        if m:
            return float(int(m.group(1)))
        # Fallback para texto renderizado pelo Discord (ex: "em 2 minutos")
        low = str(raw).lower()
        m = re.search(r"em\s+(\d+)\s+min", low)
        if m:
            return now_ts + (int(m.group(1)) * 60)
        m = re.search(r"em\s+(\d+)\s+h", low)
        if m:
            return now_ts + (int(m.group(1)) * 3600)
        m = re.search(r"em\s+(\d+)\s+dia", low)
        if m:
            return now_ts + (int(m.group(1)) * 86400)
    return None


def _extract_host_id_from_message(message: discord.Message | None) -> int:
    if message is None:
        return 0
    embed = (message.embeds or [None])[0]
    if embed is None:
        return int(getattr(getattr(message, "author", None), "id", 0) or 0)
    for field in list(getattr(embed, "fields", []) or []):
        name = str(getattr(field, "name", "") or "").lower()
        if "organizador" in name or "host" in name:
            value = str(getattr(field, "value", "") or "")
            m = re.search(r"<@!?(\d+)>", value)
            if m:
                return int(m.group(1))
    return int(getattr(getattr(message, "author", None), "id", 0) or 0)


def _extract_winners_count_from_message(message: discord.Message | None) -> int:
    if message is None:
        return 1
    embed = (message.embeds or [None])[0]
    if embed is None:
        return 1
    for field in list(getattr(embed, "fields", []) or []):
        name = str(getattr(field, "name", "") or "").lower()
        if "vencedor" in name:
            value = str(getattr(field, "value", "") or "").strip()
            m = re.search(r"\d+", value)
            if m:
                return max(1, int(m.group(0)))
    return 1


#  Embed builder 

def _build_giveaway_embed(
    *,
    giveaway_id: int,
    host: discord.Member | discord.User | None,
    prize: str,
    winners_count: int,
    ends_at: float,
    entries_count: int,
    ended: bool = False,
    cancelled: bool = False,
    winners: list[int] | None = None,
) -> discord.Embed:
    """Build the giveaway embed."""
    if cancelled:
        color = discord.Color.dark_grey()
        title = f"🎉 Sorteio #{giveaway_id} — Cancelado"
    elif ended:
        color = discord.Color.green()
        title = f"🎉 Sorteio #{giveaway_id} — Finalizado"
    else:
        color = discord.Color.blue()
        title = f"🎉 Sorteio #{giveaway_id}"

    embed = discord.Embed(title=title, color=color)
    embed.add_field(name="🎁 Prêmio", value=prize, inline=False)

    if host:
        embed.add_field(name="🎯 Organizador", value=host.mention, inline=True)

    if not ended and not cancelled:
        import time
        remaining = max(0, ends_at - time.time())
        embed.add_field(
            name="⏰ Encerra em",
            value=f"<t:{int(ends_at)}:R>",
            inline=True,
        )
    elif cancelled:
        embed.add_field(name="Status", value="❌ Cancelado", inline=True)
    else:
        if winners:
            mentions = ", ".join(f"<@{uid}>" for uid in winners)
            embed.add_field(name="🏆 Vencedor(es)", value=mentions, inline=False)
        else:
            embed.add_field(name="🏆 Vencedor(es)", value="Nenhum participante", inline=False)

    embed.add_field(
        name="👥 Participantes",
        value=str(entries_count),
        inline=True,
    )

    if winners_count > 1 and not cancelled:
        embed.add_field(name="🎲 Vencedores", value=str(winners_count), inline=True)

    embed.set_footer(text=f"ID: {giveaway_id}")
    return embed


#  View 

class GiveawayView(discord.ui.View):
    """Persistent view with a join/leave button."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="🎉 Participar",
        style=discord.ButtonStyle.primary,
        custom_id="giveaway_enter",
    )
    async def enter(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """Toggle participation in giveaway."""
        if interaction.message is None:
            await interaction.response.send_message("Erro interno.", ephemeral=True)
            return

        fallback_id = _extract_giveaway_id_from_message(interaction.message)

        giveaway = giveaways_repo.get_giveaway_by_message(interaction.message.id)
        if not giveaway:
            if fallback_id > 0:
                giveaway = giveaways_repo.get_giveaway(fallback_id)
                if giveaway and interaction.guild:
                    try:
                        same_guild = int(giveaway.get("guild_id") or 0) == int(interaction.guild.id)
                    except (TypeError, ValueError):
                        same_guild = False
                    if not same_guild:
                        giveaway = None
            if not giveaway and fallback_id > 0 and interaction.guild is not None and interaction.message is not None:
                # Self-healing: recria registro ausente de forma deterministica via ID do embed.
                try:
                    parsed_ends_at = _extract_ends_at_from_message(interaction.message)
                    if parsed_ends_at is None:
                        logger.warning(
                            "giveaway.self_heal.missing_ends_at message_id=%s extracted_id=%s",
                            int(getattr(interaction.message, "id", 0) or 0),
                            int(fallback_id or 0),
                        )
                        raise ValueError("missing_ends_at_in_embed")
                    giveaways_repo.upsert_giveaway_record(
                        giveaway_id=int(fallback_id),
                        guild_id=int(interaction.guild.id),
                        channel_id=int(getattr(interaction.channel, "id", 0) or 0),
                        message_id=int(getattr(interaction.message, "id", 0) or 0),
                        host_id=int(_extract_host_id_from_message(interaction.message) or int(interaction.user.id)),
                        prize=_extract_prize_from_message(interaction.message),
                        winners_count=_extract_winners_count_from_message(interaction.message),
                        ends_at=float(parsed_ends_at),
                    )
                    giveaway = giveaways_repo.get_giveaway(fallback_id)
                except Exception:
                    logger.warning(
                        "giveaway.self_heal.failed extracted_id=%s",
                        int(fallback_id or 0),
                        exc_info=True,
                    )
            if not giveaway:
                logger.warning(
                    "giveaway.lookup.failed message_id=%s guild_id=%s extracted_id=%s channel_id=%s",
                    int(getattr(interaction.message, "id", 0) or 0),
                    int(getattr(getattr(interaction, "guild", None), "id", 0) or 0),
                    int(fallback_id or 0),
                    int(getattr(getattr(interaction, "channel", None), "id", 0) or 0),
                )
                await interaction.response.send_message(
                    "Sorteio não encontrado.", ephemeral=True
                )
                return

        if giveaway["ended"] or giveaway["cancelled"]:
            await interaction.response.send_message(
                "Este sorteio já foi encerrado.", ephemeral=True
            )
            return

        # Fallback: se o watcher atrasar/falhar, finaliza no primeiro clique após expirar.
        import time
        try:
            is_expired = float(giveaway.get("ends_at") or 0.0) <= time.time()
        except (TypeError, ValueError):
            is_expired = False
        if is_expired:
            fresh = giveaways_repo.get_giveaway(int(giveaway["id"]))
            if fresh and (fresh["ended"] or fresh["cancelled"]):
                await interaction.response.send_message(
                    "Este sorteio já foi encerrado.", ephemeral=True
                )
                return
            try:
                await _finalize_giveaway(giveaway)
            except Exception:
                logger.warning(
                    "giveaway.finalize_on_click.failed gid=%s message_id=%s",
                    int(giveaway.get("id") or 0),
                    int(getattr(interaction.message, "id", 0) or 0),
                    exc_info=True,
                )
            await interaction.response.send_message(
                "Este sorteio expirou e foi encerrado agora.",
                ephemeral=True,
            )
            return

        gid = giveaway["id"]
        uid = interaction.user.id

        if giveaways_repo.has_entered(gid, uid):
            if giveaways_repo.remove_entry(gid, uid):
                action = "saiu"
            else:
                action = "ja_nao_estava"
        else:
            if giveaways_repo.add_entry(gid, uid):
                action = "entrou"
            else:
                # Em clique simultâneo, o insert pode falhar por UNIQUE.
                action = "ja_estava"

        # Update embed with new count
        entries_count = giveaways_repo.count_entries(gid)
        host = interaction.guild.get_member(giveaway["host_id"]) if interaction.guild else None
        embed = _build_giveaway_embed(
            giveaway_id=gid,
            host=host,
            prize=giveaway["prize"],
            winners_count=giveaway["winners_count"],
            ends_at=giveaway["ends_at"],
            entries_count=entries_count,
        )
        await interaction.response.edit_message(embed=embed)
        if action == "entrou":
            await interaction.followup.send("✅ Você entrou no sorteio!", ephemeral=True)
        elif action == "ja_estava":
            await interaction.followup.send("ℹ️ Você já estava no sorteio.", ephemeral=True)
        elif action == "ja_nao_estava":
            await interaction.followup.send("ℹ️ Você já não estava no sorteio.", ephemeral=True)
        else:
            await interaction.followup.send("❎ Você saiu do sorteio.", ephemeral=True)


#  Watcher 

_giveaway_watcher_started = False
_giveaway_finalize_locks: dict[int, asyncio.Lock] = {}


async def _giveaway_watcher() -> None:
    """Background task that checks for expired giveaways."""
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            expired = giveaways_repo.get_active_giveaways()
            for giveaway in expired:
                await _finalize_giveaway(giveaway)
        except Exception:
            logger.warning("giveaway.watcher.error", exc_info=True)
        await asyncio.sleep(15)


async def _finalize_giveaway(giveaway: dict) -> None:
    """End a giveaway and announce winners."""
    gid = giveaway["id"]
    lock = _giveaway_finalize_locks.setdefault(int(gid), asyncio.Lock())
    async with lock:
        fresh = giveaways_repo.get_giveaway(int(gid))
        if not fresh or fresh["ended"] or fresh["cancelled"]:
            return
        giveaways_repo.end_giveaway(gid)

        winners = giveaways_repo.pick_winners(gid, giveaway["winners_count"])
        entries_count = giveaways_repo.count_entries(gid)

        guild = bot.get_guild(giveaway["guild_id"])
        if not guild:
            return

        channel = guild.get_channel(giveaway["channel_id"])
        if not channel:
            return

        host = guild.get_member(giveaway["host_id"])
        embed = _build_giveaway_embed(
            giveaway_id=gid,
            host=host,
            prize=giveaway["prize"],
            winners_count=giveaway["winners_count"],
            ends_at=giveaway["ends_at"],
            entries_count=entries_count,
            ended=True,
            winners=winners,
        )

        # Disable button
        view = discord.ui.View(timeout=None)
        btn = discord.ui.Button(
            label="🎉 Encerrado",
            style=discord.ButtonStyle.secondary,
            custom_id="giveaway_enter",
            disabled=True,
        )
        view.add_item(btn)

        try:
            msg = await channel.fetch_message(giveaway["message_id"])
            await msg.edit(embed=embed, view=view)
        except Exception:
            logger.warning("giveaway.edit_message.failed gid=%s", gid, exc_info=True)

        # Announce winners
        if winners:
            mentions = ", ".join(f"<@{uid}>" for uid in winners)
            try:
                await channel.send(
                    f"🎉 **Sorteio #{gid}** finalizado!\n"
                    f"🎁 Prêmio: **{giveaway['prize']}**\n"
                    f"🏆 Vencedor(es): {mentions}\n\n"
                    f"Parabéns! 🥳",
                    allowed_mentions=discord.AllowedMentions(users=True),
                )
            except Exception:
                logger.warning("giveaway.announce.failed gid=%s", gid, exc_info=True)
        else:
            try:
                await channel.send(
                    f"🎉 **Sorteio #{gid}** finalizado, mas não houve participantes."
                )
            except Exception:
                pass


def start_giveaway_watcher() -> None:
    """Start the giveaway watcher task (call once at bot ready)."""
    global _giveaway_watcher_started
    if not _giveaway_watcher_started:
        bot.loop.create_task(_giveaway_watcher())
        _giveaway_watcher_started = True


#  Commands 

@bot.tree.command(name="sorteio", description="Criar um sorteio")
@app_commands.describe(
    duracao="Duração (ex: 1h, 30m, 1d2h, 2h30m)",
    premio="O que será sorteado",
    vencedores="Número de vencedores (padrão: 1)",
)
@command_logger("sorteio")
async def sorteio(
    interaction: discord.Interaction,
    duracao: str,
    premio: str,
    vencedores: int = 1,
) -> None:
    """Create a giveaway."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(interaction.user, guild_config):
        await interaction.response.send_message(
            "❌ Sem permissão para criar sorteios.", ephemeral=True
        )
        return
    await safe_defer(interaction, ephemeral=True)
    if not await ensure_guild_interaction(interaction):
        return

    seconds = _parse_duration(duracao)
    if seconds is None:
        await interaction.followup.send(
            "❌ Duração inválida. Use formato como: `1h`, `30m`, `1d`, `2h30m`\n"
            "Máximo: 30 dias.",
            ephemeral=True,
        )
        return

    if vencedores < 1:
        vencedores = 1
    if vencedores > 50:
        vencedores = 50

    if len(premio) > 500:
        await interaction.followup.send(
            "❌ Prêmio muito longo (máximo 500 caracteres).",
            ephemeral=True,
        )
        return

    import time
    ends_at = time.time() + seconds

    giveaway_id = giveaways_repo.create_giveaway(
        guild_id=interaction.guild.id,
        host_id=interaction.user.id,
        prize=premio,
        winners_count=vencedores,
        ends_at=ends_at,
    )
    if int(giveaway_id or 0) <= 0:
        logger.error(
            "giveaway.create.invalid_id guild_id=%s host_id=%s",
            getattr(interaction.guild, "id", 0),
            getattr(interaction.user, "id", 0),
        )
        await interaction.followup.send(
            "❌ Não foi possível criar o sorteio agora. Tente novamente.",
            ephemeral=True,
        )
        return


    embed = _build_giveaway_embed(
        giveaway_id=giveaway_id,
        host=interaction.user,
        prize=premio,
        winners_count=vencedores,
        ends_at=ends_at,
        entries_count=0,
    )

    view = GiveawayView()
    msg = await interaction.channel.send(embed=embed, view=view)
    try:
        giveaways_repo.upsert_giveaway_record(
            giveaway_id=int(giveaway_id),
            guild_id=int(interaction.guild.id),
            channel_id=int(interaction.channel.id),
            message_id=int(msg.id),
            host_id=int(interaction.user.id),
            prize=str(premio),
            winners_count=int(vencedores),
            ends_at=float(ends_at),
            created_at=float(time.time()),
        )
        giveaways_repo.set_giveaway_message(giveaway_id, msg.id, interaction.channel.id)
        persisted = giveaways_repo.get_giveaway(int(giveaway_id))
        if not persisted:
            logger.error(
                "giveaway.create.persist_missing giveaway_id=%s message_id=%s guild_id=%s",
                int(giveaway_id),
                int(msg.id),
                int(interaction.guild.id),
            )
    except Exception:
        logger.warning(
            "giveaway.set_message.failed giveaway_id=%s message_id=%s channel_id=%s",
            int(giveaway_id),
            int(msg.id),
            int(interaction.channel.id),
            exc_info=True,
        )

    dur_text = _format_duration(seconds)
    await interaction.followup.send(
        f"✅ Sorteio **#{giveaway_id}** criado! Duração: **{dur_text}**",
        ephemeral=True,
    )


@bot.tree.command(name="reroll", description="Re-sortear vencedores de um sorteio")
@app_commands.describe(id="ID do sorteio")
@command_logger("reroll")
async def reroll(interaction: discord.Interaction, id: int) -> None:
    """Re-roll winners for a finished giveaway."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(interaction.user, guild_config):
        await interaction.response.send_message(
            "❌ Sem permissão.", ephemeral=True
        )
        return
    await safe_defer(interaction, ephemeral=True)
    if not await ensure_guild_interaction(interaction):
        return

    giveaway = giveaways_repo.get_giveaway(id)
    if not giveaway or giveaway["guild_id"] != interaction.guild.id:
        await interaction.followup.send(
            f"❌ Sorteio **#{id}** não encontrado.", ephemeral=True
        )
        return

    if not giveaway["ended"] or giveaway["cancelled"]:
        await interaction.followup.send(
            "❌ Só é possível re-sortear sorteios finalizados.", ephemeral=True
        )
        return

    winners = giveaways_repo.pick_winners(id, giveaway["winners_count"])
    if not winners:
        await interaction.followup.send(
            "❌ Não há participantes para re-sortear.", ephemeral=True
        )
        return

    entries_count = giveaways_repo.count_entries(id)
    host = interaction.guild.get_member(giveaway["host_id"])
    embed = _build_giveaway_embed(
        giveaway_id=id,
        host=host,
        prize=giveaway["prize"],
        winners_count=giveaway["winners_count"],
        ends_at=giveaway["ends_at"],
        entries_count=entries_count,
        ended=True,
        winners=winners,
    )

    # Update the original message
    if giveaway["message_id"] and giveaway["channel_id"]:
        try:
            channel = interaction.guild.get_channel(giveaway["channel_id"])
            if channel:
                msg = await channel.fetch_message(giveaway["message_id"])
                await msg.edit(embed=embed)
        except Exception:
            pass

    mentions = ", ".join(f"<@{uid}>" for uid in winners)
    await interaction.channel.send(
        f"🔄 **Re-sorteio #{id}**!\n"
        f"🎁 Prêmio: **{giveaway['prize']}**\n"
        f"🏆 Novo(s) vencedor(es): {mentions}\n\n"
        f"Parabéns! 🥳",
        allowed_mentions=discord.AllowedMentions(users=True),
    )
    await interaction.followup.send("✅ Re-sorteio realizado!", ephemeral=True)


@bot.tree.command(
    name="cancelar-sorteio",
    description="Cancelar um sorteio ativo",
)
@app_commands.describe(id="ID do sorteio")
@command_logger("cancelar-sorteio")
async def cancelar_sorteio(interaction: discord.Interaction, id: int) -> None:
    """Cancel an active giveaway."""
    guild_config = await get_ready_config(interaction, "utilities")
    if guild_config is None:
        return
    if not can_manage_messages(interaction.user, guild_config):
        await interaction.response.send_message(
            "❌ Sem permissão.", ephemeral=True
        )
        return
    await safe_defer(interaction, ephemeral=True)
    if not await ensure_guild_interaction(interaction):
        return

    giveaway = giveaways_repo.get_giveaway(id)
    if not giveaway or giveaway["guild_id"] != interaction.guild.id:
        await interaction.followup.send(
            f"❌ Sorteio **#{id}** não encontrado.", ephemeral=True
        )
        return

    if giveaway["ended"]:
        await interaction.followup.send(
            "❌ Este sorteio já foi encerrado.", ephemeral=True
        )
        return

    giveaways_repo.cancel_giveaway(id)
    entries_count = giveaways_repo.count_entries(id)
    host = interaction.guild.get_member(giveaway["host_id"])
    embed = _build_giveaway_embed(
        giveaway_id=id,
        host=host,
        prize=giveaway["prize"],
        winners_count=giveaway["winners_count"],
        ends_at=giveaway["ends_at"],
        entries_count=entries_count,
        cancelled=True,
        ended=True,
    )

    # Disable button
    view = discord.ui.View(timeout=None)
    btn = discord.ui.Button(
        label="🎉 Cancelado",
        style=discord.ButtonStyle.secondary,
        custom_id="giveaway_enter",
        disabled=True,
    )
    view.add_item(btn)

    if giveaway["message_id"] and giveaway["channel_id"]:
        try:
            channel = interaction.guild.get_channel(giveaway["channel_id"])
            if channel:
                msg = await channel.fetch_message(giveaway["message_id"])
                await msg.edit(embed=embed, view=view)
        except Exception:
            pass

    await interaction.followup.send(
        f"✅ Sorteio **#{id}** cancelado.", ephemeral=True
    )

