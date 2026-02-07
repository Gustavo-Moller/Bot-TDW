import discord
import inspect

from app.bot_instance import bot
from app.utils import is_admin, user_tag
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


def _build_support_embed() -> discord.Embed:
    description = (
        "AlguÃ©m no servidor estÃ¡ te incomodando?\n"
        "Utilize esse sistema para reportar um membro ou pedir suporte.\n\n"
        "**Como usar:**\n"
        "01 Escolha uma das opÃ§Ãµes abaixo;\n"
        "02 Preencha o formulÃ¡rio;\n"
        "03 Aguarde nosso atendimento.\n\n"
        "HorÃ¡rio de atendimento garantido: 13:00 atÃ© as 23:00."
    )
    return discord.Embed(
        title="Suporte",
        description=description,
        color=discord.Color.purple(),
    )


def _safe_thread_name(prefix: str, name: str, owner_id: int | None = None) -> str:
    if owner_id:
        base = f"{prefix}-u{int(owner_id)}-{name}".lower()
    else:
        base = f"{prefix}-{name}".lower()
    raw = "".join(ch for ch in base if ch.isalnum() or ch in {"-", "_"})
    raw = raw.strip("-_") or "ticket"
    return raw[:90]


def _parse_thread_owner(name: str) -> tuple[int | None, str]:
    parts = [part for part in str(name or "").split("-") if part]
    owner_id = None
    label_parts = []
    for part in parts:
        if part == "assumido":
            continue
        if part.startswith("u") and part[1:].isdigit() and owner_id is None:
            owner_id = int(part[1:])
            continue
        label_parts.append(part)
    label = "-".join(label_parts).strip() or "ticket"
    return owner_id, label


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


async def _ensure_thread_participant_can_reply(
    thread: discord.Thread, member: discord.Member | None
) -> None:
    """Ensure a ticket participant can reply inside the private thread.

    Some guild setups deny ``send_messages_in_threads`` at channel level.
    We try to:
    1) make sure the user is added to the thread;
    2) grant per-member ``send_messages_in_threads`` overwrite on parent channel.
    """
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
    """Fetch thread members in a version-safe way.

    Discord libraries may expose ``Thread.fetch_members`` as either:
    - an async iterator, or
    - a coroutine returning a sequence.
    """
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
    """Remove non-staff participants from closed private thread."""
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
        self.type_field = None
        self.target_field = None
        if support_type.strip().lower() in {"denÃºncias", "denuncias", "reportar staff"}:
            self.target_field = discord.ui.TextInput(
                label="UsuÃ¡rio denunciado (ID ou @)",
                placeholder="Ex: 1234567890 ou @usuario",
                required=False,
                max_length=100,
            )
        self.description_field = discord.ui.TextInput(
            label="DescriÃ§Ã£o do problema",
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
                "Comando disponÃ­vel apenas em servidor.", ephemeral=True
            )
            return
        guild_config = await get_guild_config(interaction.guild.id)
        channel_id = int(getattr(guild_config, "support_ticket_channel_id", 0) or 0)
        if channel_id <= 0:
            await interaction.response.send_message(
                "Canal de tickets nÃ£o configurado no painel.", ephemeral=True
            )
            return
        channel = interaction.guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Canal de tickets invÃ¡lido.", ephemeral=True
            )
            return
        user_perms = channel.permissions_for(interaction.user)
        if not user_perms.view_channel:
            await interaction.response.send_message(
                "VocÃª nÃ£o tem permissÃ£o para ver o canal de tickets. "
                "PeÃ§a para liberarem o acesso ao canal escolhido no painel.",
                ephemeral=True,
            )
            return
        me = interaction.guild.me
        if me:
            perms = channel.permissions_for(me)
            if not perms.create_private_threads or not perms.send_messages:
                await interaction.response.send_message(
                    "Bot sem permissÃ£o para criar tÃ³pico neste canal.",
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
        embed.add_field(
            name="Membro",
            value=f"{interaction.user.mention}",
            inline=True,
        )
        embed.add_field(name="Tipo", value=str(self.support_type), inline=True)
        if self.target_field:
            embed.add_field(
                name="Denunciado",
                value=str(self.target_field.value),
                inline=True,
            )
        embed.add_field(name="DescriÃ§Ã£o", value=str(self.description_field.value), inline=False)
        view = SupportTicketActions()
        staff_mentions = _build_staff_mentions(interaction.guild, guild_config)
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


class SupportTicketActions(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self._claimed_by: int | None = None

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
            await interaction.response.send_message("AÃ§Ã£o invÃ¡lida.", ephemeral=True)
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
            try:
                owner_id, label = _parse_thread_owner(thread.name)
                await thread.edit(
                    name=_safe_thread_name("assumido", label, owner_id=owner_id),
                    reason="Ticket assumido",
                )
                if owner_id:
                    await _ensure_thread_participant_can_reply(
                        thread, interaction.guild.get_member(owner_id)
                    )
            except discord.HTTPException:
                pass
        self._claimed_by = interaction.user.id
        close_button = next(
            (item for item in self.children if isinstance(item, discord.ui.Button) and item.custom_id == "support_ticket_close"),
            None,
        )
        if close_button:
            close_button.disabled = False
        if interaction.message:
            await interaction.message.edit(view=self)
        await interaction.response.send_message(
            f"Ticket assumido por {interaction.user.mention}.", ephemeral=False
        )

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
            await interaction.response.send_message("AÃ§Ã£o invÃ¡lida.", ephemeral=True)
            return
        guild_config = await get_guild_config(interaction.guild.id)
        thread = interaction.channel
        owner_id = None
        if isinstance(thread, discord.Thread):
            owner_id, _ = _parse_thread_owner(thread.name)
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
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if interaction.message:
            await interaction.message.edit(view=self)
        await interaction.response.send_message("Ticket fechado.", ephemeral=True)
        if isinstance(thread, discord.Thread):
            await _restrict_closed_thread_to_staff(
                thread, guild_config, owner_id=owner_id
            )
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
                parent = (
                    thread.guild.get_channel(log_channel_id)
                    if log_channel_id
                    else thread.parent
                )
                if isinstance(parent, discord.TextChannel):
                    owner_id, label = _parse_thread_owner(thread.name)
                    closed_by = interaction.user
                    log_embed = discord.Embed(
                        title="Ticket fechado",
                        color=discord.Color.gold(),
                        timestamp=discord.utils.utcnow(),
                    )
                    log_embed.add_field(
                        name="TÃ³pico",
                        value=thread.mention,
                        inline=False,
                    )
                    if owner_id:
                        log_embed.add_field(
                            name="Autor",
                            value=f"<@{owner_id}>",
                            inline=True,
                        )
                    log_embed.add_field(
                        name="Fechado por",
                        value=f"{closed_by.mention}",
                        inline=True,
                    )
                    if label:
                        log_embed.add_field(name="Tipo", value=label, inline=True)
                    log_embed.add_field(
                        name="Link",
                        value=thread.jump_url,
                        inline=False,
                    )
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


class SupportTicketView(discord.ui.View):
    def __init__(self, support_types: list[str] | None = None):
        super().__init__(timeout=None)
        parsed = _parse_support_types(support_types or [])
        if not parsed:
            options = [
                discord.SelectOption(label="Suporte nÃ£o configurado", value="not_configured")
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
                "Tipos de suporte nÃ£o configurados.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(SupportTicketModal(value))


async def send_support_form_message(channel: discord.TextChannel, support_types: list[str]):
    embed = _build_support_embed()
    view = SupportTicketView(support_types=support_types)
    await channel.send(embed=embed, view=view)


def register_support_view() -> None:
    bot.add_view(SupportTicketView())
    bot.add_view(SupportTicketActions())

