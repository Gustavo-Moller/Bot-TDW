import io
import re
import time
import logging
import unicodedata
from datetime import timedelta
from urllib.parse import urlparse

import discord

import config
from db import repositories
from app.bot_instance import bot
from app.discord_helpers import LOGS_INSTA, LOGS_MENSAGENS, LOGS_URL, ensure_log_channel
from app.events.message_helpers import (
    handle_anti_spam as _handle_anti_spam,
    is_insta_channel,
    mark_skip_delete,
    should_skip_delete_log,
)
from app.commands.support_tickets import enforce_support_ticket_message_policy
from app.utils import user_tag
from app.xp.manager import award_message_xp
from db.repositories import get_guild_config
from utils.text import truncate_text
from utils.permissions import can_manage_messages, is_admin

URL_REGEX = re.compile(r"https?://\S+", re.IGNORECASE)
_insta_webhook_cache: dict[int, discord.Webhook] = {}
_insta_view_registered = False
_notifications_view_registered = False
_SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
_SUPPORTED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
logger = logging.getLogger("bot.events.messages")
_GENDER_FEMALE_KEYS = ("mulher", "feminino", "female", "girl", "garota", "menina", "mina")
_GENDER_MALE_KEYS = ("homem", "masculino", "male", "boy", "garoto", "menino", "macho")


def _unique_urls(urls: list[str]) -> list[str]:
    unique = []
    seen = set()
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        unique.append(url)
    return unique


def _format_author_text(author: discord.abc.User | None, fallback: str = "Desconhecido") -> str:
    if not author:
        return fallback
    return f"{author.mention} ({user_tag(author)})"


def _format_channel_text(channel: discord.abc.GuildChannel) -> str:
    return channel.mention


def _message_context(message: discord.Message) -> tuple[str, str]:
    return _format_author_text(message.author), _format_channel_text(message.channel)


def _build_message_embed(title: str, color: discord.Color) -> discord.Embed:
    return discord.Embed(
        title=title,
        color=color,
        timestamp=discord.utils.utcnow(),
    )


def _add_author_channel_fields(embed: discord.Embed, author_text: str, channel_text: str) -> None:
    embed.add_field(name="Membro:", value=author_text, inline=False)
    embed.add_field(name="Canal:", value=channel_text, inline=False)


def _add_message_context_fields(embed: discord.Embed, message: discord.Message) -> None:
    author_text, channel_text = _message_context(message)
    _add_author_channel_fields(embed, author_text, channel_text)


def _should_award_xp(message: discord.Message) -> bool:
    if not isinstance(message.author, discord.Member):
        return False
    return bool(message.content or message.attachments or message.embeds or message.stickers)


def _normalize_match_text(value: object) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def _detect_gender_from_member_roles(member: discord.Member) -> str:
    female_score = 0
    male_score = 0
    for role in list(getattr(member, "roles", []) or []):
        role_name = _normalize_match_text(getattr(role, "name", ""))
        if not role_name:
            continue
        for key in _GENDER_FEMALE_KEYS:
            if key in role_name:
                female_score += 1
        for key in _GENDER_MALE_KEYS:
            if key in role_name:
                male_score += 1
    if female_score > male_score and female_score > 0:
        return "female"
    if male_score > female_score and male_score > 0:
        return "male"
    return "unknown"


def _insta_gender_channel_block_reason(message: discord.Message, guild_config) -> str | None:
    if not isinstance(message.author, discord.Member):
        return None
    member_gender = _detect_gender_from_member_roles(message.author)
    if member_gender == "unknown":
        return None

    channel_id = int(getattr(message.channel, "id", 0) or 0)
    boys_channel_id = int(getattr(guild_config, "insta_boys_channel_id", 0) or 0)
    girls_channel_id = int(getattr(guild_config, "insta_girls_channel_id", 0) or 0)
    if boys_channel_id <= 0:
        boys_channel_id = int(getattr(config, "DEFAULT_INSTA_BOYS_CHANNEL_ID", 0) or 0)
    if girls_channel_id <= 0:
        girls_channel_id = int(getattr(config, "DEFAULT_INSTA_GIRLS_CHANNEL_ID", 0) or 0)

    if member_gender == "male" and channel_id == girls_channel_id:
        return "quem tem tag boy deve postar apenas no insta-boy"
    if member_gender == "female" and channel_id == boys_channel_id:
        return "quem tem tag girl deve postar apenas no insta-girl"
    return None


def _build_urls(message: discord.Message) -> list[str]:
    urls = URL_REGEX.findall(message.content or "")
    if message.attachments:
        urls.extend(att.url for att in message.attachments if att.url)
    return urls


def _attachment_urls(message: discord.Message) -> set[str]:
    urls: set[str] = set()
    for att in message.attachments or []:
        if att.url:
            urls.add(att.url)
        proxy_url = getattr(att, "proxy_url", None)
        if proxy_url:
            urls.add(proxy_url)
    return urls


def _normalize_allowed_domains(raw) -> set[str]:
    values: list[str] = []
    if isinstance(raw, list):
        values = [str(item or "") for item in raw]
    elif isinstance(raw, str):
        values = raw.replace(",", "\n").splitlines()
    normalized = set()
    for value in values:
        domain = str(value or "").strip().lower()
        if domain.startswith("http://"):
            domain = domain[7:]
        elif domain.startswith("https://"):
            domain = domain[8:]
        domain = domain.strip().strip("/")
        if "/" in domain:
            domain = domain.split("/", 1)[0].strip()
        if domain.startswith("www."):
            domain = domain[4:]
        if domain and "." in domain:
            normalized.add(domain)
    return normalized


def _extract_url_domain(url: str) -> str:
    try:
        parsed = urlparse(str(url or "").strip())
    except Exception:
        return ""
    host = str(parsed.netloc or "").strip().lower()
    if not host:
        return ""
    if "@" in host:
        host = host.rsplit("@", 1)[-1]
    if ":" in host:
        host = host.split(":", 1)[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def _is_url_allowed(url: str, allowed_domains: set[str]) -> bool:
    host = _extract_url_domain(url)
    if not host:
        return False
    for domain in allowed_domains:
        if host == domain or host.endswith(f".{domain}"):
            return True
    return False


def _anti_link_enabled(guild_config) -> bool:
    return bool(getattr(guild_config, "anti_link_enabled", False))


async def _handle_anti_link(message: discord.Message, guild_config) -> bool:
    if not _anti_link_enabled(guild_config):
        return False
    if not isinstance(message.author, discord.Member):
        return False
    if is_admin(message.author, guild_config) or can_manage_messages(
        message.author, guild_config
    ):
        return False

    urls = _build_urls(message)
    if not urls:
        return False
    attachment_urls = _attachment_urls(message)
    allowed_domains = _normalize_allowed_domains(
        getattr(guild_config, "anti_link_allowed_domains", [])
    )
    blocked_urls = [
        url for url in urls if url not in attachment_urls and not _is_url_allowed(url, allowed_domains)
    ]
    if not blocked_urls:
        return False

    should_delete = bool(getattr(guild_config, "anti_link_delete_messages", True))
    should_log = bool(getattr(guild_config, "anti_link_log", True))
    timeout_minutes = int(getattr(guild_config, "anti_link_timeout_minutes", 0) or 0)

    if should_delete:
        try:
            mark_skip_delete(message.id)
            await message.delete()
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass

    timeout_applied = False
    if timeout_minutes > 0:
        until = discord.utils.utcnow() + timedelta(minutes=max(1, timeout_minutes))
        try:
            await message.author.timeout(until, reason="Bloqueio de links")
            timeout_applied = True
        except (discord.Forbidden, discord.HTTPException, AttributeError):
            timeout_applied = False

    if should_log:
        channel_logs = await _get_url_log_channel(message.guild, guild_config)
        if channel_logs:
            embed = _build_message_embed("Link bloqueado", discord.Color.red())
            _add_message_context_fields(embed, message)
            embed.add_field(
                name="URLs:",
                value=truncate_text("\n".join(_unique_urls(blocked_urls)), 1024),
                inline=False,
            )
            embed.add_field(
                name="Mensagem:",
                value=truncate_text(message.content or "Sem conteudo", 1024),
                inline=False,
            )
            action_text = "Mensagem removida"
            if timeout_applied:
                action_text += f" + timeout ({timeout_minutes} min)"
            embed.add_field(name="Ação:", value=action_text, inline=False)
            embed.add_field(name="Link:", value=message.jump_url, inline=False)
            await channel_logs.send(embed=embed)

    return True


async def _enforce_suggestion_channel_only_slash(
    message: discord.Message, guild_config
) -> bool:
    suggestion_channel_id = int(getattr(guild_config, "suggestion_channel_id", 0) or 0)
    if suggestion_channel_id <= 0:
        return False
    if int(getattr(message.channel, "id", 0) or 0) != suggestion_channel_id:
        return False
    if not isinstance(message.channel, discord.TextChannel):
        return False

    try:
        mark_skip_delete(message.id)
        await message.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return True

    warning = (
        f"{message.author.mention} use o comando `/sugestao` para enviar ideias aqui."
    )
    try:
        warn_msg = await message.channel.send(warning)
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return True

    try:
        await warn_msg.delete(delay=8)
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        pass
    return True


async def _build_log_image(message: discord.Message) -> tuple[discord.File | None, str | None]:
    if not message.attachments:
        return None, None
    att = message.attachments[0]
    try:
        data = await att.read()
    except (discord.HTTPException, discord.NotFound, discord.Forbidden):
        return None, None
    if not data:
        return None, None
    filename = att.filename or "imagem"
    return discord.File(io.BytesIO(data), filename=filename), f"attachment://{filename}"


def _has_insta_media(message: discord.Message) -> bool:
    if message.attachments:
        return True
    for embed in message.embeds:
        if embed.image and embed.image.url:
            return True
        if embed.thumbnail and embed.thumbnail.url:
            return True
        if embed.video and embed.video.url:
            return True
        if embed.type in {"image", "video"} and embed.url:
            return True
    return False


def _get_attachment_extension(filename: str) -> str:
    name = str(filename or "").strip().lower()
    if "." not in name:
        return ""
    return "." + name.rsplit(".", 1)[-1]


def _is_supported_insta_attachment(att) -> bool:
    content_type = str(getattr(att, "content_type", "") or "").strip().lower()
    if content_type.startswith("image/") or content_type.startswith("video/"):
        return True
    ext = _get_attachment_extension(str(getattr(att, "filename", "") or ""))
    return ext in _SUPPORTED_IMAGE_EXTENSIONS or ext in _SUPPORTED_VIDEO_EXTENSIONS


async def _collect_valid_insta_attachments(
    message: discord.Message,
) -> tuple[list[tuple[str, bytes]], str | None]:
    if not message.attachments:
        return [], "texto sem mídia"
    valid_attachments: list[tuple[str, bytes]] = []
    for att in message.attachments:
        if not _is_supported_insta_attachment(att):
            return [], "mídia não suportada"
        try:
            data = await att.read()
        except (discord.HTTPException, discord.NotFound, discord.Forbidden):
            return [], "anexo inválido"
        if not data:
            return [], "anexo inválido"
        valid_attachments.append((att.filename or "arquivo", data))
    if not valid_attachments:
        return [], "anexo inválido"
    return valid_attachments, None


async def _get_insta_webhook(channel: discord.TextChannel) -> discord.Webhook | None:
    cached = _insta_webhook_cache.get(channel.id)
    if cached:
        return cached
    try:
        hooks = await channel.webhooks()
    except discord.Forbidden:
        return None
    bot_id = bot.user.id if bot.user else None
    for hook in hooks:
        if hook.user and hook.user.id == bot_id and hook.name == "Insta Repost":
            _insta_webhook_cache[channel.id] = hook
            return hook
    try:
        hook = await channel.create_webhook(name="Insta Repost")
    except discord.Forbidden:
        return None
    _insta_webhook_cache[channel.id] = hook
    return hook


class _InstaCommentModal(discord.ui.Modal, title="Adicionar comentario"):
    comment = discord.ui.TextInput(label="Comentario", max_length=500, style=discord.TextStyle.long)

    def __init__(self, view: "InstaPostView", post_id: int):
        super().__init__()
        self._view = view
        self._post_id = post_id

    async def on_submit(self, interaction: discord.Interaction):
        text = (self.comment.value or "").strip()
        logger.debug(
            "insta.comment_modal.submit user_id=%s length=%s",
            getattr(interaction.user, "id", None),
            len(text),
        )
        if not text:
            await interaction.response.send_message("Comentario vazio.", ephemeral=True)
            return
        await repositories.add_insta_comment(self._post_id, interaction.user.id, text, time.time())
        logger.debug("insta.comment_modal.saved post_id=%s", self._post_id)
        await interaction.response.defer()
        await self._view.update_message(interaction)


class InstaPostView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.message_id: int | None = None
        self.channel_id: int | None = None
        self.webhook_id: int | None = None
        self._set_labels(0, 0)

    def _set_labels(self, like_count: int, comment_count: int):
        if hasattr(self, "like_button"):
            self.like_button.label = str(like_count)
        if hasattr(self, "comment_button"):
            self.comment_button.label = str(comment_count)
        if hasattr(self, "view_button"):
            self.view_button.label = str(comment_count)
        if hasattr(self, "like_view_button"):
            self.like_view_button.label = str(like_count)

    async def _refresh_labels(self, post_id: int):
        likes = await repositories.get_insta_like_count(post_id)
        comments = await repositories.get_insta_comment_count(post_id)
        self._set_labels(likes, comments)

    async def update_message(self, interaction: discord.Interaction) -> None:
        post_id = interaction.message.id if interaction.message else None
        logger.debug(
            "insta.update_message.start post_id=%s user_id=%s",
            post_id,
            getattr(interaction.user, "id", None),
        )
        if post_id:
            await self._refresh_labels(post_id)
        message = interaction.message
        if message:
            self.message_id = message.id
            if hasattr(message, "channel") and message.channel:
                self.channel_id = message.channel.id
        webhook_id = getattr(message, "webhook_id", None) if message else None
        channel_id = self.channel_id or (message.channel.id if message and message.channel else None)
        if webhook_id and channel_id:
            webhook = _insta_webhook_cache.get(channel_id)
            if not webhook or webhook.id != webhook_id:
                try:
                    channel = interaction.client.get_channel(channel_id)
                    if channel is None:
                        channel = await interaction.client.fetch_channel(channel_id)
                    hooks = await channel.webhooks()
                    webhook = next((hook for hook in hooks if hook.id == webhook_id), None)
                    if webhook:
                        _insta_webhook_cache[channel_id] = webhook
                except discord.HTTPException:
                    webhook = None
            if webhook:
                try:
                    logger.debug("insta.update_message.try webhook_edit_message post_id=%s", post_id)
                    await webhook.edit_message(message.id, view=self)
                    return
                except discord.HTTPException as exc:
                    logger.debug("insta.update_message.webhook_edit_failed post_id=%s error=%s", post_id, exc)
        if message is not None:
            try:
                logger.debug("insta.update_message.try message_edit post_id=%s", post_id)
                await message.edit(view=self)
                return
            except discord.HTTPException as exc:
                logger.debug("insta.update_message.message_edit_failed post_id=%s error=%s", post_id, exc)
        if interaction.response.is_done():
            try:
                logger.debug("insta.update_message.try edit_original_response post_id=%s", post_id)
                await interaction.edit_original_response(view=self)
                return
            except discord.HTTPException as exc:
                logger.debug("insta.update_message.edit_original_failed post_id=%s error=%s", post_id, exc)
        else:
            try:
                logger.debug("insta.update_message.try response_edit_message post_id=%s", post_id)
                await interaction.response.edit_message(view=self)
                return
            except discord.HTTPException as exc:
                logger.debug("insta.update_message.response_edit_failed post_id=%s error=%s", post_id, exc)
        try:
            if interaction.message is not None:
                await interaction.message.edit(view=self)
                return
        except discord.HTTPException as exc:
            logger.debug("insta.update_message.fallback_edit_failed post_id=%s error=%s", post_id, exc)
        if not self.channel_id or not self.message_id:
            return
        channel = interaction.client.get_channel(self.channel_id)
        if channel is None:
            try:
                channel = await interaction.client.fetch_channel(self.channel_id)
            except discord.HTTPException:
                return
        try:
            msg = await channel.fetch_message(self.message_id)
            if msg.webhook_id:
                hooks = await channel.webhooks()
                webhook = next((hook for hook in hooks if hook.id == msg.webhook_id), None)
                if webhook:
                    _insta_webhook_cache[self.channel_id] = webhook
                    await webhook.edit_message(msg.id, view=self)
                    return
            await msg.edit(view=self)
        except discord.HTTPException:
            return

    async def _can_delete(self, interaction: discord.Interaction) -> bool:
        post_id = interaction.message.id if interaction.message else None
        author_id = await repositories.get_insta_post_author(post_id) if post_id else None
        if author_id and interaction.user.id == author_id:
            return True
        if interaction.guild and isinstance(interaction.user, discord.Member):
            perms = interaction.user.guild_permissions
            return perms.manage_messages or perms.administrator
        return False

    @discord.ui.button(
        emoji="\N{HEAVY BLACK HEART}",
        label="0",
        style=discord.ButtonStyle.secondary,
        custom_id="insta_like",
    )
    async def like_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        post_id = interaction.message.id if interaction.message else None
        logger.debug(
            "insta.like.toggle post_id=%s user_id=%s",
            post_id,
            getattr(interaction.user, "id", None),
        )
        if not post_id:
            await interaction.response.send_message("Post invalido.", ephemeral=True)
            return
        liked = await repositories.toggle_insta_like(post_id, interaction.user.id, time.time())
        logger.debug("insta.like.toggled post_id=%s liked=%s", post_id, liked)
        # Botao permanece vermelho (estado global). Confirmacao é ephemera.
        status_msg = "Curtida adicionada." if liked else "Curtida removida."
        await interaction.response.send_message(status_msg, ephemeral=True)
        await self.update_message(interaction)

    @discord.ui.button(emoji="💬", label="0", style=discord.ButtonStyle.secondary, custom_id="insta_comment")
    async def comment_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        post_id = interaction.message.id if interaction.message else None
        logger.debug(
            "insta.comment.open_modal post_id=%s user_id=%s",
            post_id,
            getattr(interaction.user, "id", None),
        )
        if not post_id:
            await interaction.response.send_message("Post invalido.", ephemeral=True)
            return
        await interaction.response.send_modal(_InstaCommentModal(self, post_id))

    @discord.ui.button(emoji="📸", label="0", style=discord.ButtonStyle.secondary, custom_id="insta_like_view")
    async def like_view_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        post_id = interaction.message.id if interaction.message else None
        logger.debug(
            "insta.like.list_users post_id=%s user_id=%s",
            post_id,
            getattr(interaction.user, "id", None),
        )
        if not post_id:
            await interaction.response.send_message("Post invalido.", ephemeral=True)
            return
        users = await repositories.get_insta_like_users(post_id, limit=25)
        if not users:
            await interaction.response.send_message("Sem curtidas ainda.", ephemeral=True)
            return
        mentions = [f"<@{uid}>" for uid in users]
        await interaction.response.send_message("Curtidas:\n" + " ".join(mentions), ephemeral=True)

    @discord.ui.button(emoji="👁️", label="0", style=discord.ButtonStyle.secondary, custom_id="insta_comment_view")
    async def view_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        post_id = interaction.message.id if interaction.message else None
        logger.debug(
            "insta.comment.list post_id=%s user_id=%s",
            post_id,
            getattr(interaction.user, "id", None),
        )
        if not post_id:
            await interaction.response.send_message("Post invalido.", ephemeral=True)
            return
        comments = await repositories.get_insta_comments(post_id, limit=15)
        if not comments:
            await interaction.response.send_message("Sem comentarios ainda.", ephemeral=True)
            return
        lines = [f"<@{user_id}>: {text}" for user_id, text in comments]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @discord.ui.button(emoji="🗑️", label="", style=discord.ButtonStyle.secondary, custom_id="insta_delete")
    async def delete_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._can_delete(interaction):
            await interaction.response.send_message("Sem permissao para apagar.", ephemeral=True)
            return
        await interaction.response.defer()
        try:
            await interaction.message.delete()
        finally:
            post_id = interaction.message.id if interaction.message else None
            if post_id:
                await repositories.delete_insta_post(post_id)


class NotificationsRoleView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        emoji="🔔",
        label="Notificar",
        style=discord.ButtonStyle.primary,
        custom_id="notifications_toggle",
    )
    async def notify_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Comando indisponivel fora de servidores.",
                ephemeral=True,
            )
            return
        guild_config = await get_guild_config(interaction.guild.id)
        role_id = int(getattr(guild_config, "notifications_role_id", 0) or 0)
        if not role_id:
            role_id = int(getattr(config, "NOTIFICATIONS_ROLE_ID", 0) or 0)
        if not role_id:
            await interaction.response.send_message(
                "Cargo de notificacoes nao configurado.",
                ephemeral=True,
            )
            return
        role = interaction.guild.get_role(role_id)
        if role is None:
            await interaction.response.send_message(
                "Cargo de notificacoes nao encontrado.",
                ephemeral=True,
            )
            return
        bot_member = interaction.guild.me or interaction.guild.get_member(
            interaction.client.user.id
        )
        if not bot_member or not bot_member.guild_permissions.manage_roles:
            await interaction.response.send_message(
                "Bot sem permissao para gerenciar cargos.",
                ephemeral=True,
            )
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message(
                "Cargo de notificacoes invalido.",
                ephemeral=True,
            )
            return
        if role >= bot_member.top_role:
            await interaction.response.send_message(
                "Meu cargo precisa estar acima do cargo de notificacoes.",
                ephemeral=True,
            )
            return
        try:
            if role in interaction.user.roles:
                await interaction.user.remove_roles(role, reason="Opt-out notificacoes")
                description = f"Cargo {role.mention} removido!"
                color = discord.Color.red()
            else:
                await interaction.user.add_roles(role, reason="Opt-in notificacoes")
                description = f"Cargo {role.mention} adicionado!"
                color = discord.Color.green()
        except discord.Forbidden:
            await interaction.response.send_message(
                "Sem permissao para alterar seu cargo.",
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            await interaction.response.send_message(
                "Falha ao atualizar o cargo.",
                ephemeral=True,
            )
            return
        embed = discord.Embed(
            title="Notificações",
            description=description,
            color=color,
        )
        await interaction.response.send_message(
            embed=embed,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions(roles=True),
        )


def register_insta_view() -> None:
    global _insta_view_registered
    if _insta_view_registered:
        return
    bot.add_view(InstaPostView())
    _insta_view_registered = True


def register_notifications_view() -> None:
    global _notifications_view_registered
    if _notifications_view_registered:
        return
    bot.add_view(NotificationsRoleView())
    _notifications_view_registered = True


async def _get_message_log_channel(guild: discord.Guild, guild_config):
    return await ensure_log_channel(guild, LOGS_MENSAGENS, guild_config=guild_config)


async def _get_url_log_channel(guild: discord.Guild, guild_config):
    return await ensure_log_channel(guild, LOGS_URL, guild_config=guild_config)


async def _get_insta_log_channel(guild: discord.Guild, guild_config):
    return await ensure_log_channel(guild, LOGS_INSTA, guild_config=guild_config)


async def _log_insta_post(message: discord.Message, guild_config) -> None:
    if not is_insta_channel(message, guild_config):
        return
    channel_logs = await _get_insta_log_channel(message.guild, guild_config)
    if channel_logs is None:
        return
    embed = _build_message_embed("Insta: postado", discord.Color.green())
    _add_message_context_fields(embed, message)
    embed.add_field(
        name="Conteudo:",
        value=truncate_text(message.content or "Sem conteudo", 1024),
        inline=False,
    )
    attachment_urls = [att.url for att in message.attachments] if message.attachments else []
    log_file, log_image_url = await _build_log_image(message)
    if attachment_urls:
        embed.add_field(name="Anexos:", value="\n".join(attachment_urls), inline=False)
    if log_image_url:
        embed.set_image(url=log_image_url)
    embed.add_field(name="Link:", value=message.jump_url, inline=False)
    if log_file:
        await channel_logs.send(embed=embed, file=log_file)
    else:
        await channel_logs.send(embed=embed)


async def _log_insta_delete(message: discord.Message, guild_config) -> None:
    if not is_insta_channel(message, guild_config):
        return
    channel_logs = await _get_insta_log_channel(message.guild, guild_config)
    if channel_logs is None:
        return
    embed = _build_message_embed("Insta: apagado", discord.Color.red())
    _add_message_context_fields(embed, message)
    embed.add_field(
        name="Conteudo:",
        value=truncate_text(message.content or "Sem conteudo", 1024),
        inline=False,
    )
    attachment_urls = [att.url for att in message.attachments] if message.attachments else []
    log_file, log_image_url = await _build_log_image(message)
    if attachment_urls:
        embed.add_field(name="Anexos:", value="\n".join(attachment_urls), inline=False)
    if log_image_url:
        embed.set_image(url=log_image_url)
    if log_file:
        await channel_logs.send(embed=embed, file=log_file)
    else:
        await channel_logs.send(embed=embed)


async def _log_insta_blocked(message: discord.Message, guild_config, reason: str) -> None:
    if not is_insta_channel(message, guild_config):
        return
    channel_logs = await _get_insta_log_channel(message.guild, guild_config)
    if channel_logs is None:
        return
    embed = _build_message_embed("Insta: bloqueado", discord.Color.orange())
    _add_message_context_fields(embed, message)
    embed.add_field(name="Motivo:", value=reason, inline=False)
    embed.add_field(
        name="Conteudo:",
        value=truncate_text(message.content or "Sem conteudo", 1024),
        inline=False,
    )
    attachment_urls = [att.url for att in message.attachments] if message.attachments else []
    if attachment_urls:
        embed.add_field(name="Anexos:", value="\n".join(attachment_urls), inline=False)
    embed.add_field(name="Link:", value=message.jump_url, inline=False)
    await channel_logs.send(embed=embed)


async def _repost_insta_message(message: discord.Message, guild_config) -> bool:
    if not config.INSTA_REPOST_ENABLED:
        return False
    if not is_insta_channel(message, guild_config):
        return False
    if message.author.bot:
        return False
    logger.debug(
        "insta.repost.start message_id=%s author_id=%s",
        message.id,
        getattr(message.author, "id", 0),
    )

    gender_block_reason = _insta_gender_channel_block_reason(message, guild_config)
    if gender_block_reason:
        await _log_insta_blocked(message, guild_config, gender_block_reason)
        warning = f"{gender_block_reason}."
        try:
            mark_skip_delete(message.id)
            await message.delete()
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass
        try:
            await message.author.send(
                f"Seu post foi bloqueado em {message.guild.name} ({message.channel.mention}): {warning}"
            )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass
        return True

    attachments_data, block_reason = await _collect_valid_insta_attachments(message)
    if block_reason:
        if str(block_reason).strip().lower() != "texto sem mídia":
            await _log_insta_blocked(message, guild_config, block_reason)
        try:
            mark_skip_delete(message.id)
            await message.delete()
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass
        return True

    def _build_files():
        return [
            discord.File(io.BytesIO(data), filename=name)
            for name, data in attachments_data
        ]

    content = message.content or ""
    content = f"{message.author.mention} {content}".strip()
    view = InstaPostView()
    try:
        sent = None
        if isinstance(message.channel, discord.TextChannel):
            webhook = await _get_insta_webhook(message.channel)
        else:
            webhook = None
        allowed_mentions = discord.AllowedMentions(users=True, roles=False, everyone=False)
        if webhook:
            try:
                sent = await webhook.send(
                    content=content or message.author.mention,
                    username=getattr(message.author, "display_name", str(message.author)),
                    avatar_url=message.author.display_avatar.url if message.author else None,
                    files=_build_files() if attachments_data else None,
                    allowed_mentions=allowed_mentions,
                    wait=True,
                    view=view,
                )
            except TypeError:
                sent = None
        if not sent:
            sent = await message.channel.send(
                content=content or message.author.mention,
                files=_build_files(),
                view=view,
                allowed_mentions=allowed_mentions,
            )
        elif not getattr(sent, "components", None):
            try:
                await webhook.delete_message(sent.id)
            except Exception:
                logger.warning("insta.repost.delete_webhook_message.failed msg_id=%s", getattr(sent, "id", 0), exc_info=True)
            sent = await message.channel.send(
                content=content or message.author.mention,
                files=_build_files(),
                view=view,
                allowed_mentions=allowed_mentions,
            )
        if sent:
            logger.debug(
                "insta.repost.sent message_id=%s channel_id=%s",
                sent.id,
                getattr(sent.channel, "id", 0),
            )
            await _log_insta_post(message, guild_config)
            view.message_id = sent.id
            view.channel_id = sent.channel.id
            if webhook:
                view.webhook_id = webhook.id
            try:
                bot.add_view(view, message_id=sent.id)
            except Exception:
                logger.warning("insta.repost.add_view.failed msg_id=%s", sent.id, exc_info=True)
            await repositories.upsert_insta_post(
                sent.id,
                sent.channel.id,
                message.author.id,
                time.time(),
            )
            try:
                if webhook and getattr(sent, "webhook_id", None):
                    await webhook.edit_message(sent.id, view=view)
                else:
                    await sent.edit(view=view)
            except Exception:
                logger.warning("insta.repost.edit_view.failed msg_id=%s", sent.id, exc_info=True)
        mark_skip_delete(message.id)
        await message.delete()
    except (discord.Forbidden, discord.HTTPException, discord.NotFound):
        logger.warning("insta.repost.failed message_id=%s", message.id, exc_info=True)
        return False
    return True


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    if before.guild is None:
        return
    guild_config = await get_guild_config(before.guild.id)
    if before.author.bot:
        return
    if before.content == after.content:
        return
    channel_logs = await _get_message_log_channel(before.guild, guild_config)
    if channel_logs is None:
        return
    embed = _build_message_embed("Mensagem atualizada", discord.Color.orange())
    _add_message_context_fields(embed, before)
    embed.add_field(name="Antiga:", value=before.content or "Sem conteudo", inline=False)
    embed.add_field(name="Nova:", value=after.content or "Sem conteudo", inline=False)
    await channel_logs.send(embed=embed)


@bot.event
async def on_message_delete(message: discord.Message):
    if message.guild is None:
        return
    if should_skip_delete_log(message.id, window_seconds=30):
        return
    guild_config = await get_guild_config(message.guild.id)
    if message.author and message.author.bot:
        return
    await _log_insta_delete(message, guild_config)
    channel_logs = await _get_message_log_channel(message.guild, guild_config)
    if channel_logs is None:
        return
    content = message.content or "Sem conteudo"
    attachment_urls = [att.url for att in message.attachments] if message.attachments else []
    embed = _build_message_embed("Mensagem apagada", discord.Color.red())
    _add_message_context_fields(embed, message)
    embed.add_field(name="Conteudo:", value=content, inline=False)
    if attachment_urls:
        embed.add_field(name="Anexos:", value="\n".join(attachment_urls), inline=False)
        if content == "Sem conteudo":
            embed.set_image(url=attachment_urls[0])
    await channel_logs.send(embed=embed)


@bot.event
async def on_message(message: discord.Message):
    if message.guild is None:
        return
    guild_config = await get_guild_config(message.guild.id)
    if message.author.bot:
        return
    if await _repost_insta_message(message, guild_config):
        return
    if await enforce_support_ticket_message_policy(message, guild_config):
        return
    if await _enforce_suggestion_channel_only_slash(message, guild_config):
        return
    if is_insta_channel(message, guild_config):
        return
    if await _handle_anti_spam(message, guild_config):
        return
    if await _handle_anti_link(message, guild_config):
        return
    await _log_insta_post(message, guild_config)
    if _should_award_xp(message):
        await award_message_xp(message.guild.id, message.author.id, guild_config)
    urls = _build_urls(message)
    if urls:
        channel_logs = await _get_url_log_channel(message.guild, guild_config)
        if channel_logs:
            unique_urls = _unique_urls(urls)
            embed = _build_message_embed("URL detectada", discord.Color.blue())
            _add_message_context_fields(embed, message)
            embed.add_field(
                name="URLs:",
                value=truncate_text("\n".join(unique_urls), 1024),
                inline=False,
            )
            embed.add_field(
                name="Mensagem:",
                value=truncate_text(message.content or "Sem conteudo", 1024),
                inline=False,
            )
            embed.add_field(name="Link:", value=message.jump_url, inline=False)
            await channel_logs.send(embed=embed)

    await bot.process_commands(message)
