import inspect
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from app.bot_instance import bot
from app.utils import is_admin
from db.repositories import get_guild_config


def _parse_support_types(raw: list[str]) -> list[dict]:
    options = []
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        if "|" in text:
            label, desc = text.split("|", 1)
        elif "=" in text:
            label, desc = text.split("=", 1)
        else:
            label, desc = text, ""
        label = label.strip()
        desc = desc.strip()
        if not label:
            continue
        options.append({"label": label, "description": desc})
    return options


def _build_support_embed(hours_start: str = "13:00", hours_end: str = "23:00") -> discord.Embed:
    description = (
        "Alguem no servidor esta te incomodando?\n"
        "Utilize esse sistema para reportar um membro ou pedir suporte.\n\n"
        "**Como usar:**\n"
        "01 Escolha uma das opcoes abaixo;\n"
        "02 Preencha o formulario;\n"
        "03 Aguarde nosso atendimento.\n\n"
        f"Horario de atendimento garantido: {hours_start} ate as {hours_end}."
    )
    return discord.Embed(
        title="Suporte",
        description=description,
        color=discord.Color.purple(),
    )


def _safe_thread_name(
    prefix: str,
    name: str,
    owner_id: int | None = None,
    claimer_id: int | None = None,
) -> str:
    if owner_id:
        base = f"{prefix}-u{int(owner_id)}-{name}".lower()
    else:
        base = f"{prefix}-{name}".lower()
    if claimer_id:
        base = f"s{int(claimer_id)}-{base}"
    raw = "".join(ch for ch in base if ch.isalnum() or ch in {"-", "_"})
    raw = raw.strip("-_") or "ticket"
    return raw[:90]


def _parse_thread_meta(name: str) -> tuple[int | None, int | None, str]:
    parts = [part for part in str(name or "").split("-") if part]
    owner_id = None
    claimer_id = None
    label_parts = []
    for part in parts:
        if part == "assumido":
            continue
        if part.startswith("s") and part[1:].isdigit() and claimer_id is None:
            claimer_id = int(part[1:])
            continue
        if part.startswith("u") and part[1:].isdigit() and owner_id is None:
            owner_id = int(part[1:])
            continue
        label_parts.append(part)
    label = "-".join(label_parts).strip() or "ticket"
    return owner_id, claimer_id, label


def _is_support_staff(member: discord.Member, guild_config) -> bool:
    if is_admin(member, guild_config):
        return True
    staff_ids = set(getattr(guild_config, "support_staff_role_ids", []) or [])
    if not staff_ids:
        return False
    return any(role.id in staff_ids for role in member.roles)


def _build_staff_mentions(guild: discord.Guild, guild_config) -> str:
    staff_ids = list(getattr(guild_config, "support_staff_role_ids", []) or [])
    mentions = []
    for role_id in staff_ids:
        role = guild.get_role(int(role_id))
        if role:
            mentions.append(role.mention)
    return " ".join(mentions).strip()


def _parse_hhmm_minutes(value: str, fallback_minutes: int) -> int:
    raw = str(value or "").strip()
    try:
        hour_text, minute_text = raw.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return (hour * 60) + minute
    except (ValueError, TypeError):
        pass
    return int(fallback_minutes)


def _is_within_support_hours(guild_config) -> bool:
    start_minutes = _parse_hhmm_minutes(
        str(getattr(guild_config, "support_business_hours_start", "13:00") or "13:00"),
        13 * 60,
    )
    end_minutes = _parse_hhmm_minutes(
        str(getattr(guild_config, "support_business_hours_end", "23:00") or "23:00"),
        23 * 60,
    )
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    now_minutes = (int(now.hour) * 60) + int(now.minute)
    if start_minutes == end_minutes:
        return True
    if start_minutes < end_minutes:
        return start_minutes <= now_minutes < end_minutes
    return now_minutes >= start_minutes or now_minutes < end_minutes


async def _ensure_thread_participant_can_reply(
    thread: discord.Thread, member: discord.Member | None
) -> None:
    if member is None:
        return
    try:
        await thread.add_user(member)
    except discord.HTTPException:
        pass

    parent = thread.parent
    if not isinstance(parent, discord.TextChannel):
        return

    try:
        perms = parent.permissions_for(member)
    except Exception:
        return
    if perms.send_messages_in_threads:
        return

    try:
        overwrite = parent.overwrites_for(member)
        overwrite.send_messages_in_threads = True
        await parent.set_permissions(
            member,
            overwrite=overwrite,
            reason="Garantir resposta no ticket privado",
        )
    except discord.HTTPException:
        pass


async def _fetch_thread_members_safe(thread: discord.Thread) -> list[discord.Member]:
    try:
        fetched = thread.fetch_members()
        if hasattr(fetched, "__aiter__"):
            return [member async for member in fetched]
        if inspect.isawaitable(fetched):
            fetched = await fetched
        if fetched is None:
            return []
        if hasattr(fetched, "__aiter__"):
            return [member async for member in fetched]
        return list(fetched)
    except (discord.HTTPException, TypeError):
        return []


async def _restrict_closed_thread_to_staff(
    thread: discord.Thread, guild_config, owner_id: int | None = None
) -> None:
    members = await _fetch_thread_members_safe(thread)
    bot_member = getattr(thread.guild, "me", None)
    bot_id = int(bot_member.id) if bot_member else 0

    candidate_ids: set[int] = set()
    if owner_id:
        candidate_ids.add(int(owner_id))
    for member in members:
        member_id = int(getattr(member, "id", 0) or 0)
        if member_id:
            candidate_ids.add(member_id)

    for member_id in candidate_ids:
        if member_id == bot_id:
            continue
        guild_member = thread.guild.get_member(member_id)
        if guild_member and _is_support_staff(guild_member, guild_config):
            continue
        try:
            await thread.remove_user(discord.Object(id=member_id))
        except discord.HTTPException:
            pass


class SupportTicketModal(discord.ui.Modal):
    def __init__(self, support_type: str):
        super().__init__(title=f"Novo ticket: {support_type}")
        self.support_type = support_type
        self.target_field = None
        if support_type.strip().lower() in {"denuncias", "denuncias", "reportar staff"}:
            self.target_field = discord.ui.TextInput(
                label="Usuario denunciado (ID ou @)",
                placeholder="Ex: 1234567890 ou @usuario",
                required=False,
                max_length=100,
            )
        self.description_field = discord.ui.TextInput(
            label="Descricao do problema",
            style=discord.TextStyle.paragraph,
            required=True,
            max_length=1500,
        )
        if self.target_field:
            self.add_item(self.target_field)
        self.add_item(self.description_field)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                "Comando disponivel apenas em servidor.", ephemeral=True
            )
            return
        guild_config = await get_guild_config(interaction.guild.id)
        if bool(getattr(guild_config, "support_enforce_business_hours", False)):
            if not _is_within_support_hours(guild_config):
                hours_start = str(
                    getattr(guild_config, "support_business_hours_start", "13:00") or "13:00"
                )
                hours_end = str(
                    getattr(guild_config, "support_business_hours_end", "23:00") or "23:00"
                )
                await interaction.response.send_message(
                    f"Atendimento indisponivel agora. Horario: {hours_start} ate {hours_end}.",
                    ephemeral=True,
                )
                return
        channel_id = int(getattr(guild_config, "support_ticket_channel_id", 0) or 0)
        if channel_id <= 0:
            await interaction.response.send_message(
                "Canal de tickets nao configurado no painel.", ephemeral=True
            )
            return
        channel = interaction.guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Canal de tickets invalido.", ephemeral=True
            )
            return
        user_perms = channel.permissions_for(interaction.user)
        if not user_perms.view_channel:
            await interaction.response.send_message(
                "Voce nao tem permissao para ver o canal de tickets.",
                ephemeral=True,
            )
            return
        me = interaction.guild.me
        if me:
            perms = channel.permissions_for(me)
            if not perms.create_private_threads or not perms.send_messages:
                await interaction.response.send_message(
                    "Bot sem permissao para criar topico neste canal.",
                    ephemeral=True,
                )
                return

        await interaction.response.defer(ephemeral=True)
        thread_name = _safe_thread_name(
            self.support_type,
            interaction.user.display_name,
            owner_id=interaction.user.id,
        )
        thread = await channel.create_thread(
            name=thread_name,
            type=discord.ChannelType.private_thread,
            auto_archive_duration=1440,
            invitable=False,
            reason="Ticket suporte",
        )
        await _ensure_thread_participant_can_reply(thread, interaction.user)

        embed = discord.Embed(
            title="Ticket de suporte",
            color=discord.Color.gold(),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.add_field(name="Membro", value=f"{interaction.user.mention}", inline=True)
        embed.add_field(name="Tipo", value=str(self.support_type), inline=True)
        if self.target_field:
            embed.add_field(
                name="Denunciado",
                value=str(self.target_field.value),
                inline=True,
            )
        embed.add_field(name="Descricao", value=str(self.description_field.value), inline=False)

        view = SupportTicketActions()
        mention_staff = bool(getattr(guild_config, "support_mention_staff", True))
        staff_mentions = _build_staff_mentions(interaction.guild, guild_config) if mention_staff else ""
        if staff_mentions:
            content = (
                f"{staff_mentions} {interaction.user.mention}, "
                "seu ticket foi criado aqui. Aguarde atendimento."
            )
        else:
            content = (
                f"{interaction.user.mention}, seu ticket foi criado aqui. "
                "Aguarde atendimento."
            )
        await thread.send(
            content,
            allowed_mentions=discord.AllowedMentions(roles=True, users=True),
        )
        await thread.send(embed=embed, view=view)
        await interaction.followup.send(
            f"Ticket criado em {channel.mention}: {thread.jump_url}",
            ephemeral=True,
        )


class SupportCloseModal(discord.ui.Modal):
    def __init__(self, parent_view: "SupportTicketActions", guild_config):
        super().__init__(title="Fechar ticket")
        self.parent_view = parent_view
        self.guild_config = guild_config
        required = bool(getattr(guild_config, "support_require_close_reason", False))
        self.reason_field = discord.ui.TextInput(
            label="Motivo do fechamento",
            placeholder="Informe o motivo do encerramento",
            required=required,
            max_length=500,
            style=discord.TextStyle.paragraph,
        )
        self.add_item(self.reason_field)

    async def on_submit(self, interaction: discord.Interaction):
        reason = str(self.reason_field.value or "").strip()
        await self.parent_view._finalize_close(interaction, self.guild_config, reason)


class SupportTicketActions(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Assumir ticket",
        style=discord.ButtonStyle.success,
        custom_id="support_ticket_claim",
    )
    async def claim(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ):
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("Acao invalida.", ephemeral=True)
            return
        guild_config = await get_guild_config(interaction.guild.id)
        if not _is_support_staff(interaction.user, guild_config):
            await interaction.response.send_message(
                "Apenas staff pode assumir o ticket.",
                ephemeral=True,
            )
            return
        thread = interaction.channel
        if isinstance(thread, discord.Thread):
            owner_id, claimer_id, label = _parse_thread_meta(thread.name)
            if claimer_id and claimer_id != interaction.user.id:
                await interaction.response.send_message(
                    "Ticket ja assumido por outro membro da equipe.",
                    ephemeral=True,
                )
                return
            try:
                await thread.edit(
                    name=_safe_thread_name(
                        "assumido",
                        label,
                        owner_id=owner_id,
                        claimer_id=interaction.user.id,
                    ),
                    reason="Ticket assumido",
                )
                if owner_id:
                    await _ensure_thread_participant_can_reply(
                        thread, interaction.guild.get_member(owner_id)
                    )
            except discord.HTTPException:
                pass
        await interaction.response.send_message(
            f"Ticket assumido por {interaction.user.mention}.", ephemeral=False
        )

    async def _finalize_close(self, interaction: discord.Interaction, guild_config, reason: str) -> None:
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("Acao invalida.", ephemeral=True)
            return
        thread = interaction.channel
        owner_id = None
        claimer_id = None
        label = ""
        if isinstance(thread, discord.Thread):
            owner_id, claimer_id, label = _parse_thread_meta(thread.name)
        is_staff = _is_support_staff(interaction.user, guild_config)
        is_owner = owner_id is not None and interaction.user.id == owner_id
        if isinstance(thread, discord.Thread) and not is_owner:
            members = await _fetch_thread_members_safe(thread)
            if any(m.id == interaction.user.id for m in members):
                is_owner = True
        if not is_staff and not is_owner:
            await interaction.response.send_message(
                "Apenas staff ou o autor do ticket pode fechar.",
                ephemeral=True,
            )
            return
        if (
            bool(getattr(guild_config, "support_lock_to_claimer", False))
            and is_staff
            and claimer_id
            and interaction.user.id != int(claimer_id)
        ):
            await interaction.response.send_message(
                "Somente quem assumiu este ticket pode fechar.",
                ephemeral=True,
            )
            return

        close_reason = str(reason or "").strip()
        if bool(getattr(guild_config, "support_require_close_reason", False)) and not close_reason:
            await interaction.response.send_message(
                "Motivo obrigatorio para fechar este ticket.",
                ephemeral=True,
            )
            return
        if not close_reason:
            close_reason = "Sem motivo informado"

        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if interaction.message:
            await interaction.message.edit(view=self)
        await interaction.response.send_message("Ticket fechado.", ephemeral=True)

        if isinstance(thread, discord.Thread):
            await _restrict_closed_thread_to_staff(thread, guild_config, owner_id=owner_id)
            try:
                await thread.send(
                    "Ticket fechado. Obrigado!",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException:
                pass
            try:
                log_channel_id = int(
                    getattr(guild_config, "support_ticket_log_channel_id", 0) or 0
                )
                parent = thread.guild.get_channel(log_channel_id) if log_channel_id else thread.parent
                if isinstance(parent, discord.TextChannel):
                    closed_by = interaction.user
                    log_embed = discord.Embed(
                        title="Ticket fechado",
                        color=discord.Color.gold(),
                        timestamp=discord.utils.utcnow(),
                    )
                    log_embed.add_field(name="Topico", value=thread.mention, inline=False)
                    if owner_id:
                        log_embed.add_field(name="Autor", value=f"<@{owner_id}>", inline=True)
                    log_embed.add_field(name="Fechado por", value=f"{closed_by.mention}", inline=True)
                    if label:
                        log_embed.add_field(name="Tipo", value=label, inline=True)
                    log_embed.add_field(name="Motivo", value=close_reason, inline=False)
                    log_embed.add_field(name="Link", value=thread.jump_url, inline=False)
                    await parent.send(
                        embed=log_embed,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
            except discord.HTTPException:
                pass
            try:
                await thread.edit(archived=True, locked=True, reason="Ticket fechado")
            except discord.HTTPException:
                pass

    @discord.ui.button(
        label="Fechar ticket",
        style=discord.ButtonStyle.danger,
        custom_id="support_ticket_close",
        disabled=False,
    )
    async def close(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ):
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("Acao invalida.", ephemeral=True)
            return
        guild_config = await get_guild_config(interaction.guild.id)
        if bool(getattr(guild_config, "support_require_close_reason", False)):
            await interaction.response.send_modal(SupportCloseModal(self, guild_config))
            return
        await self._finalize_close(interaction, guild_config, reason="")


class SupportTicketView(discord.ui.View):
    def __init__(
        self,
        support_types: list[str] | None = None,
        support_require_close_reason: bool = False,
        support_lock_to_claimer: bool = False,
    ):
        super().__init__(timeout=None)
        self.support_require_close_reason = bool(support_require_close_reason)
        self.support_lock_to_claimer = bool(support_lock_to_claimer)
        parsed = _parse_support_types(support_types or [])
        if not parsed:
            options = [
                discord.SelectOption(label="Suporte nao configurado", value="not_configured")
            ]
            disabled = True
        else:
            options = [
                discord.SelectOption(
                    label=item["label"][:100],
                    value=item["label"][:100],
                    description=item["description"][:100] or None,
                )
                for item in parsed[:25]
            ]
            disabled = False
        self.add_item(_SupportTypeSelect(options, disabled=disabled))


class _SupportTypeSelect(discord.ui.Select):
    def __init__(self, options: list[discord.SelectOption], disabled: bool = False):
        super().__init__(
            placeholder="Escolha o tipo de suporte...",
            options=options,
            custom_id="support_ticket_select_type",
            min_values=1,
            max_values=1,
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction):
        value = self.values[0] if self.values else ""
        if not value or value == "not_configured":
            await interaction.response.send_message(
                "Tipos de suporte nao configurados.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(SupportTicketModal(value))


async def enforce_support_ticket_message_policy(message: discord.Message, guild_config) -> bool:
    if message.guild is None:
        return False
    if not bool(getattr(guild_config, "support_lock_to_claimer", False)):
        return False
    channel = message.channel
    if not isinstance(channel, discord.Thread):
        return False

    support_base_channel_id = int(getattr(guild_config, "support_ticket_channel_id", 0) or 0)
    parent_id = int(getattr(channel.parent, "id", 0) or 0)
    if support_base_channel_id <= 0 or parent_id != support_base_channel_id:
        return False

    owner_id, claimer_id, _label = _parse_thread_meta(channel.name)
    if not claimer_id:
        return False
    if int(message.author.id) == int(claimer_id):
        return False
    if owner_id and int(message.author.id) == int(owner_id):
        return False
    if not _is_support_staff(message.author, guild_config):
        return False

    try:
        await message.delete()
    except discord.HTTPException:
        return False

    try:
        warn_embed = discord.Embed(
            title="Ação restrita",
            description=f"{message.author.mention} somente quem assumiu este ticket pode responder.",
            color=discord.Color.orange(),
            timestamp=discord.utils.utcnow(),
        )
        await channel.send(
            embed=warn_embed,
            delete_after=8,
            allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False),
        )
    except discord.HTTPException:
        pass
    return True


async def send_support_form_message(
    channel: discord.TextChannel,
    support_types: list[str],
    support_business_hours_start: str = "13:00",
    support_business_hours_end: str = "23:00",
):
    embed = _build_support_embed(support_business_hours_start, support_business_hours_end)
    view = SupportTicketView(support_types=support_types)
    await channel.send(embed=embed, view=view)


def register_support_view() -> None:
    bot.add_view(SupportTicketView())
    bot.add_view(SupportTicketActions())
