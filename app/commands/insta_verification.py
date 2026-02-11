"""
Instagram Verification System

Handles member verification tickets for NFT/Instagram proof validation.
Members create private threads where staff can review verification proofs.
Includes ticket claiming, closing, and logging functionality.
"""

from typing import Optional, Tuple
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from app.bot_instance import bot
from app.utils import is_admin
from db.models import GuildConfig
from db.repositories import get_guild_config


def _safe_thread_name(prefix: str, name: str, owner_id: Optional[int] = None) -> str:
    """Generate safe Discord thread name from prefix, label, and optional owner ID.
    
    Sanitizes special characters and enforces Discord's 100-char thread name limit.
    
    Args:
        prefix: Thread name prefix (e.g., "verificacao", "assumido").
        name: User display name or label.
        owner_id: Optional owner user ID to include in name.
        
    Returns:
        Sanitized thread name (alphanumeric, dash, underscore only, max 100 chars).
    """
    if owner_id:
        base = f"{prefix}-u{int(owner_id)}-{name}".lower()
    else:
        base = f"{prefix}-{name}".lower()
    raw = "".join(ch for ch in base if ch.isalnum() or ch in {"-", "_"})
    raw = raw.strip("-_") or "ticket"
    return raw[:90]


def _parse_thread_owner(name: str) -> Tuple[Optional[int], str]:
    """Extract owner user ID and label from thread name.
    
    Parses thread names in format "prefix-u123456-label" to extract user ID
    and reconstruct readable label.
    
    Args:
        name: Thread name string.
        
    Returns:
        Tuple of (owner_id or None, label_string).
    """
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


def _is_insta_staff(member: discord.Member, guild_config: GuildConfig) -> bool:
    """Check if member is Instagram verification staff.
    
    Staff status can be achieved by:
    - Being guild admin, or
    - Having insta_verification_staff role
    
    Args:
        member: Discord member to check.
        guild_config: Guild configuration.
        
    Returns:
        True if member is staff, False otherwise.
    """
    if is_admin(member, guild_config):
        return True
    staff_ids = set(getattr(guild_config, "insta_verification_staff_role_ids", []) or [])
    if not staff_ids:
        return False
    return any(role.id in staff_ids for role in member.roles)


def _build_staff_mentions(guild: discord.Guild, guild_config: GuildConfig) -> str:
    """Build mention string for all insta verification staff roles.
    
    Args:
        guild: Discord guild.
        guild_config: Guild configuration.
        
    Returns:
        Space-separated string of role mentions (empty if no roles found).
    """
    staff_ids = list(getattr(guild_config, "insta_verification_staff_role_ids", []) or [])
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


def _is_within_verification_hours(guild_config: GuildConfig) -> bool:
    start_minutes = _parse_hhmm_minutes(
        str(
            getattr(guild_config, "insta_verification_business_hours_start", "13:00")
            or "13:00"
        ),
        13 * 60,
    )
    end_minutes = _parse_hhmm_minutes(
        str(
            getattr(guild_config, "insta_verification_business_hours_end", "23:00")
            or "23:00"
        ),
        23 * 60,
    )
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    now_minutes = (int(now.hour) * 60) + int(now.minute)
    if start_minutes == end_minutes:
        return True
    if start_minutes < end_minutes:
        return start_minutes <= now_minutes < end_minutes
    return now_minutes >= start_minutes or now_minutes < end_minutes


async def _fetch_thread_members_safe(thread: discord.Thread) -> list[discord.Member]:
    """Fetch thread members in a version-safe way."""
    try:
        fetched = thread.fetch_members()
        if hasattr(fetched, "__aiter__"):
            return [member async for member in fetched]
        if hasattr(fetched, "__await__"):
            fetched = await fetched
        if fetched is None:
            return []
        if hasattr(fetched, "__aiter__"):
            return [member async for member in fetched]
        return list(fetched)
    except (discord.HTTPException, TypeError):
        return []


async def _restrict_closed_thread_to_staff(
    thread: discord.Thread, guild_config: GuildConfig, owner_id: Optional[int] = None
) -> None:
    """Remove non-staff participants from closed private verification thread."""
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
        if guild_member and _is_insta_staff(guild_member, guild_config):
            continue
        try:
            await thread.remove_user(discord.Object(id=member_id))
        except discord.HTTPException:
            pass



async def _ensure_thread_participant_can_reply(
    thread: discord.Thread, member: discord.Member | None
) -> None:
    """Ensure ticket author can reply in private thread.

    Some channel setups deny send in threads at parent level.
    This helper adds the user to thread and sets per-member overwrite
    for send_messages_in_threads when required.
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
            reason="Garantir resposta no ticket de verificacao",
        )
    except discord.HTTPException:
        pass


class InstaVerificationActions(discord.ui.View):
    """Interactive view with claim/close buttons for verification tickets."""
    
    def __init__(self):
        """Initialize button view."""
        super().__init__(timeout=None)
        self._claimed_by: Optional[int] = None

    @discord.ui.button(
        label="Assumir ticket",
        style=discord.ButtonStyle.success,
        custom_id="insta_verification_claim",
    )
    async def claim(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """Staff claims ownership of verification ticket.
        
        Renames thread to add "assumido" prefix. Only staff members allowed.
        
        Args:
            interaction: Button interaction.
            _button: Button element (unused).
        """
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("Acao invalida.", ephemeral=True)
            return
        guild_config = await get_guild_config(interaction.guild.id)
        if not _is_insta_staff(interaction.user, guild_config):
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
                    reason="Ticket verificado",
                )
                if owner_id:
                    await _ensure_thread_participant_can_reply(
                        thread, interaction.guild.get_member(owner_id)
                    )
            except discord.HTTPException:
                pass
        self._claimed_by = interaction.user.id
        if interaction.message:
            await interaction.message.edit(view=self)
        await interaction.response.send_message(
            f"Ticket assumido por {interaction.user.mention}.", ephemeral=False
        )

    @discord.ui.button(
        label="Fechar ticket",
        style=discord.ButtonStyle.danger,
        custom_id="insta_verification_close",
        disabled=False,
    )
    async def close(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """Close verification ticket, archive and lock thread.
        
        Only staff or ticket owner can close. Sends closure log to configured
        log channel if available. Disables all buttons after closure.
        
        Args:
            interaction: Button interaction.
            _button: Button element (unused).
        """
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("Acao invalida.", ephemeral=True)
            return
        guild_config = await get_guild_config(interaction.guild.id)
        thread = interaction.channel
        owner_id = None
        if isinstance(thread, discord.Thread):
            owner_id, _ = _parse_thread_owner(thread.name)
        can_close = _is_insta_staff(interaction.user, guild_config)
        if not can_close and owner_id and interaction.user.id == owner_id:
            can_close = True
        if not can_close:
            await interaction.response.send_message(
                "Apenas staff ou o autor pode fechar o ticket.",
                ephemeral=True,
            )
            return
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if interaction.message:
            try:
                await interaction.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                pass
        await interaction.response.send_message("Ticket fechado.", ephemeral=True)
        if isinstance(thread, discord.Thread):
            await _restrict_closed_thread_to_staff(thread, guild_config, owner_id=owner_id)
            try:
                await thread.edit(archived=True, locked=True, reason="Ticket fechado")
            except discord.HTTPException:
                pass

        log_channel_id = int(
            getattr(guild_config, "insta_verification_log_channel_id", 0) or 0
        )
        if log_channel_id > 0 and interaction.guild:
            log_channel = interaction.guild.get_channel(log_channel_id)
            if isinstance(log_channel, discord.TextChannel):
                embed = discord.Embed(
                    title="Ticket fechado",
                    color=discord.Color.gold(),
                    timestamp=discord.utils.utcnow(),
                )
                embed.add_field(
                    name="Topico",
                    value=thread.mention if isinstance(thread, discord.Thread) else "-",
                    inline=False,
                )
                embed.add_field(name="Autor", value=f"<@{owner_id}>" if owner_id else "-", inline=True)
                embed.add_field(
                    name="Fechado por", value=interaction.user.mention, inline=True
                )
                await log_channel.send(embed=embed)


class InstaVerificationView(discord.ui.View):
    """Initial view with button to create a new verification ticket."""
    
    def __init__(self):
        """Initialize button view."""
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Solicitar verificação",
        style=discord.ButtonStyle.primary,
        custom_id="insta_verification_open",
    )
    async def open_ticket(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """Create a new verification ticket as a private thread.
        
        Validates guild context, channel configuration, and permissions before
        creating thread. Adds member to thread and posts instructions.
        
        Args:
            interaction: Button interaction.
            _button: Button element (unused).
        """
        if interaction.guild is None:
            await interaction.response.send_message(
                "Comando disponivel apenas em servidor.", ephemeral=True
            )
            return
        guild_config = await get_guild_config(interaction.guild.id)
        if bool(getattr(guild_config, "insta_verification_enforce_business_hours", False)):
            if not _is_within_verification_hours(guild_config):
                hours_start = str(
                    getattr(guild_config, "insta_verification_business_hours_start", "13:00")
                    or "13:00"
                )
                hours_end = str(
                    getattr(guild_config, "insta_verification_business_hours_end", "23:00")
                    or "23:00"
                )
                await interaction.response.send_message(
                    f"Atendimento de verificação indisponível agora. Horário: {hours_start} até {hours_end}.",
                    ephemeral=True,
                )
                return
        channel_id = int(
            getattr(guild_config, "insta_verification_ticket_channel_id", 0) or 0
        )
        if channel_id <= 0:
            await interaction.response.send_message(
                "Canal de tickets de verificação não configurado no painel.",
                ephemeral=True,
            )
            return
        channel = interaction.guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Canal de tickets de verificação inválido.",
                ephemeral=True,
            )
            return
        user_perms = channel.permissions_for(interaction.user)
        if not user_perms.view_channel:
            await interaction.response.send_message(
                "Você não tem permissão para ver o canal de tickets. "
                "Peça para liberarem o acesso ao canal escolhido no painel.",
                ephemeral=True,
            )
            return
        me = interaction.guild.me
        if me:
            perms = channel.permissions_for(me)
            if not perms.create_private_threads or not perms.send_messages:
                await interaction.response.send_message(
                    "Bot sem permissão para criar tópico neste canal.",
                    ephemeral=True,
                )
                return
        await interaction.response.defer(ephemeral=True)
        thread_name = _safe_thread_name(
            "verificacao",
            interaction.user.display_name,
            owner_id=interaction.user.id,
        )
        thread = await channel.create_thread(
            name=thread_name,
            type=discord.ChannelType.private_thread,
            auto_archive_duration=1440,
            invitable=False,
            reason="Ticket verificacao insta",
        )
        await _ensure_thread_participant_can_reply(thread, interaction.user)
        embed = discord.Embed(
            title="Ticket de verificação",
            description=(
                "Por favor, envie uma foto segurando um objeto ou um papel\n"
                "escrito **\"NCT\"**. Nessa foto, o seu rosto deve estar nítido."
            ),
            color=discord.Color.purple(),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.add_field(
            name="Membro",
            value=f"{interaction.user.mention}",
            inline=True,
        )
        embed.add_field(name="Tipo", value="Verificacao Insta", inline=True)
        embed.set_footer(text="Todos os direitos reservados. © NCT")
        view = InstaVerificationActions()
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


def register_insta_verification_view() -> None:
    """Register persistent Discord UI views for insta verification system.
    
    Must be called at bot startup to enable button interactivity across bot restarts.
    Registers InstaVerificationView (create ticket button) and InstaVerificationActions
    (claim/close buttons in tickets).
    """
    bot.add_view(InstaVerificationView())
    bot.add_view(InstaVerificationActions())


