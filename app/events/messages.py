import asyncio
import re
import time
from collections import deque

import discord

import config
from app.bot_instance import bot
from app.discord_helpers import LOGS_MENSAGENS, LOGS_URL, ensure_log_channel, log_punishment
from app.utils import user_tag
from db.repositories import get_guild_config
from utils.permissions import can_manage_messages, is_admin, module_enabled

URL_REGEX = re.compile(r"https?://\S+", re.IGNORECASE)
MEDIA_EXTENSIONS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".bmp",
    ".tiff",
    ".heic",
    ".mp4",
    ".mov",
    ".webm",
    ".mkv",
    ".avi",
    ".m4v",
)
_INSTA_REACTION_ATTEMPTS: dict[int, float] = {}
_INSTA_REACTION_UNAVAILABLE: set[int] = set()
_SPAM_BUCKETS: dict[tuple[int, int], deque[float]] = {}
_SPAM_LAST_ACTION: dict[tuple[int, int], float] = {}
_TEXT_MUTE_EXPIRY: dict[tuple[int, int, int], float] = {}
_TEXT_MUTE_STATE: dict[tuple[int, int, int], dict[str, object]] = {}
_TEXT_MUTE_TASKS: dict[tuple[int, int, int], asyncio.Task] = {}
_TEXT_MUTE_ATTRS = (
    "send_messages",
    "add_reactions",
    "create_public_threads",
    "create_private_threads",
    "send_messages_in_threads",
)
_SKIP_DELETE_LOG_IDS: dict[int, float] = {}


def _truncate(text: str, limit: int = 1000) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3]}..."


def _is_media_attachment(attachment: discord.Attachment) -> bool:
    content_type = (attachment.content_type or "").lower()
    if content_type.startswith(("image/", "video/")):
        return True
    if attachment.width and attachment.height:
        return True
    name = (attachment.filename or "").lower()
    return name.endswith(MEDIA_EXTENSIONS)


def _has_media(message: discord.Message) -> bool:
    if any(_is_media_attachment(att) for att in message.attachments):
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


def _has_reaction(message: discord.Message, emoji_id: int) -> bool:
    for reaction in message.reactions:
        emoji = reaction.emoji
        if isinstance(emoji, (discord.Emoji, discord.PartialEmoji)) and emoji.id == emoji_id:
            return True
    return False


def _get_config_value(guild_config, name: str, default):
    value = getattr(guild_config, name, None)
    if value is None:
        return default
    return value


def _resolve_chat_channel(channel: discord.abc.GuildChannel | None):
    if isinstance(channel, discord.Thread):
        parent = channel.parent
        if isinstance(parent, discord.TextChannel):
            return parent
        return None
    if isinstance(channel, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel)):
        return channel
    return None


async def _text_mute_watcher(guild_id: int, channel_id: int, member_id: int):
    key = (guild_id, channel_id, member_id)
    try:
        while True:
            expiry = _TEXT_MUTE_EXPIRY.get(key)
            if not expiry:
                return
            wait = expiry - time.monotonic()
            if wait > 0:
                await asyncio.sleep(min(wait, 5))
                continue
            break
        guild = bot.get_guild(guild_id)
        if guild is None:
            return
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel)):
            return
        member = guild.get_member(member_id)
        if member is None:
            return
        prev = _TEXT_MUTE_STATE.pop(key, {})
        overwrite = channel.overwrites_for(member)
        changed = False
        for attr, old_value in prev.items():
            if hasattr(overwrite, attr) and getattr(overwrite, attr) is False:
                setattr(overwrite, attr, old_value)
                changed = True
        if changed:
            await channel.set_permissions(member, overwrite=overwrite, reason="Anti-spam expirado")
    finally:
        _TEXT_MUTE_EXPIRY.pop(key, None)
        _TEXT_MUTE_TASKS.pop(key, None)


async def _apply_text_mute(message: discord.Message, minutes: int) -> tuple[bool, str]:
    if minutes <= 0:
        return False, "bloqueio_desativado"
    channel = _resolve_chat_channel(message.channel)
    if channel is None or message.guild is None:
        return False, "canal_invalido"
    me = message.guild.me
    if me is None:
        return False, "bot_indisponivel"
    perms = channel.permissions_for(me)
    if not (perms.manage_channels or perms.administrator):
        return False, "sem_permissao"

    key = (message.guild.id, channel.id, message.author.id)
    now = time.monotonic()
    duration = max(1, int(minutes)) * 60
    current_expiry = _TEXT_MUTE_EXPIRY.get(key, 0.0)
    _TEXT_MUTE_EXPIRY[key] = max(current_expiry, now) + duration

    if key in _TEXT_MUTE_STATE:
        return True, "ja_aplicado"
    overwrite = channel.overwrites_for(message.author)
    prev = {attr: getattr(overwrite, attr) for attr in _TEXT_MUTE_ATTRS if hasattr(overwrite, attr)}
    _TEXT_MUTE_STATE[key] = prev
    for attr in prev:
        setattr(overwrite, attr, False)
    try:
        await channel.set_permissions(message.author, overwrite=overwrite, reason="Anti-spam (texto)")
    except (discord.Forbidden, discord.HTTPException):
        _TEXT_MUTE_STATE.pop(key, None)
        return False, "erro_permissao"
    if key not in _TEXT_MUTE_TASKS:
        _TEXT_MUTE_TASKS[key] = asyncio.create_task(
            _text_mute_watcher(message.guild.id, channel.id, message.author.id)
        )
    return True, "aplicado"


async def _handle_anti_spam(message: discord.Message, guild_config) -> bool:
    enabled = bool(
        _get_config_value(guild_config, "anti_spam_enabled", config.DEFAULT_ANTI_SPAM_ENABLED)
    )
    if not enabled:
        return False
    if not isinstance(message.author, discord.Member):
        return False
    if is_admin(message.author, guild_config) or can_manage_messages(message.author, guild_config):
        return False

    limit = int(
        _get_config_value(guild_config, "anti_spam_message_limit", config.DEFAULT_ANTI_SPAM_MESSAGE_LIMIT)
        or config.DEFAULT_ANTI_SPAM_MESSAGE_LIMIT
    )
    window = int(
        _get_config_value(guild_config, "anti_spam_window_seconds", config.DEFAULT_ANTI_SPAM_WINDOW_SECONDS)
        or config.DEFAULT_ANTI_SPAM_WINDOW_SECONDS
    )
    timeout_minutes = int(
        _get_config_value(
            guild_config, "anti_spam_timeout_minutes", config.DEFAULT_ANTI_SPAM_TIMEOUT_MINUTES
        )
        or 0
    )
    delete_messages = bool(
        _get_config_value(
            guild_config, "anti_spam_delete_messages", config.DEFAULT_ANTI_SPAM_DELETE_MESSAGES
        )
    )
    log_enabled = bool(
        _get_config_value(guild_config, "anti_spam_log", config.DEFAULT_ANTI_SPAM_LOG)
    )

    limit = max(2, min(50, limit))
    window = max(2, min(120, window))

    now = time.monotonic()
    key = (message.guild.id, message.author.id)
    bucket = _SPAM_BUCKETS.get(key)
    if bucket is None:
        bucket = deque()
        _SPAM_BUCKETS[key] = bucket
    while bucket and now - bucket[0] > window:
        bucket.popleft()
    bucket.append(now)
    if len(bucket) <= limit:
        return False

    last_action = _SPAM_LAST_ACTION.get(key, 0.0)
    cooldown = max(5.0, float(window))
    if now - last_action < cooldown:
        return True
    _SPAM_LAST_ACTION[key] = now
    bucket.clear()

    if delete_messages:
        try:
            await message.delete()
            _SKIP_DELETE_LOG_IDS[message.id] = time.monotonic()
        except (discord.Forbidden, discord.HTTPException):
            pass

    muted, reason = await _apply_text_mute(message, timeout_minutes)

    if log_enabled:
        title = "Anti-spam acionado"
        description = (
            f"{message.author.mention} ({user_tag(message.author)})\n"
            f"Canal: {message.channel.mention}\n"
            f"Limite: {limit} msgs/{window}s\n"
            f"Bloqueio chat: {timeout_minutes} min\n"
            f"Aplicado: {'sim' if muted else 'nao'}\n"
            f"Motivo: {reason}"
        )
        await log_punishment(
            message.guild, title, discord.Color.orange(), description, guild_config=guild_config
        )
    return True


def _should_attempt_insta_reactions(
    message_id: int, min_interval_seconds: int, cache_max: int
) -> bool:
    now = time.monotonic()
    min_interval = max(0, int(min_interval_seconds))
    last = _INSTA_REACTION_ATTEMPTS.get(message_id)
    if last and now - last < min_interval:
        return False
    _INSTA_REACTION_ATTEMPTS[message_id] = now
    cache_max = max(100, int(cache_max))
    if len(_INSTA_REACTION_ATTEMPTS) > cache_max:
        cutoff = now - max(min_interval * 3, 30)
        for key, ts in list(_INSTA_REACTION_ATTEMPTS.items()):
            if ts < cutoff:
                _INSTA_REACTION_ATTEMPTS.pop(key, None)
    return True


async def _maybe_add_insta_reactions(message: discord.Message, guild_config) -> None:
    default_boys = int(getattr(config, "DEFAULT_INSTA_BOYS_CHANNEL_ID", 0) or 0)
    default_girls = int(getattr(config, "DEFAULT_INSTA_GIRLS_CHANNEL_ID", 0) or 0)
    channel_ids = {
        int(getattr(guild_config, "insta_boys_channel_id", 0) or 0) or default_boys,
        int(getattr(guild_config, "insta_girls_channel_id", 0) or 0) or default_girls,
    }
    channel_ids.discard(0)
    if not channel_ids or message.channel.id not in channel_ids:
        return
    if not _has_media(message):
        return
    min_interval = int(getattr(guild_config, "insta_reaction_min_interval_seconds", 0) or 0)
    cache_max = int(getattr(guild_config, "insta_reaction_cache_max", 0) or 0)
    if not _should_attempt_insta_reactions(message.id, min_interval, cache_max):
        return
    delay_seconds = float(getattr(guild_config, "insta_reaction_delay_seconds", 0.0) or 0.0)
    delay_seconds = max(0.0, delay_seconds)
    attempts = 0
    emoji_ids = getattr(guild_config, "insta_reaction_emoji_ids", None)
    if not emoji_ids:
        emoji_ids = getattr(config, "DEFAULT_INSTA_REACTION_EMOJI_IDS", [])
    for emoji_id in emoji_ids:
        emoji_id_int = int(emoji_id)
        if emoji_id_int in _INSTA_REACTION_UNAVAILABLE:
            continue
        if _has_reaction(message, emoji_id_int):
            continue
        if attempts and delay_seconds:
            await asyncio.sleep(delay_seconds)
        attempts += 1
        emoji = message.guild.get_emoji(emoji_id_int) or bot.get_emoji(emoji_id_int)
        reaction = emoji or discord.PartialEmoji(name=f"emoji_{emoji_id_int}", id=emoji_id_int)
        try:
            await message.add_reaction(reaction)
        except discord.Forbidden:
            continue
        except discord.HTTPException as exc:
            if getattr(exc, "code", None) == 10014:
                _INSTA_REACTION_UNAVAILABLE.add(emoji_id_int)
            continue


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    if before.guild is None:
        return
    guild_config = await get_guild_config(before.guild.id)
    if module_enabled(guild_config, "utilities"):
        await _maybe_add_insta_reactions(after, guild_config)
    if before.author.bot:
        return
    if before.content == after.content:
        return
    channel_logs = await ensure_log_channel(before.guild, LOGS_MENSAGENS, guild_config=guild_config)
    if channel_logs is None:
        return
    embed = discord.Embed(
        title="Mensagem atualizada",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=f"{before.author.mention} ({user_tag(before.author)})", inline=False)
    embed.add_field(name="Canal:", value=before.channel.mention, inline=False)
    embed.add_field(name="Antiga:", value=before.content or "Sem conteudo", inline=False)
    embed.add_field(name="Nova:", value=after.content or "Sem conteudo", inline=False)
    await channel_logs.send(embed=embed)


@bot.event
async def on_message_delete(message: discord.Message):
    if message.guild is None:
        return
    delete_ts = _SKIP_DELETE_LOG_IDS.pop(message.id, None)
    if delete_ts and time.monotonic() - delete_ts < 30:
        return
    guild_config = await get_guild_config(message.guild.id)
    if message.author and message.author.bot:
        return
    channel_logs = await ensure_log_channel(message.guild, LOGS_MENSAGENS, guild_config=guild_config)
    if channel_logs is None:
        return
    author_text = "Desconhecido"
    if message.author:
        author_text = f"{message.author.mention} ({user_tag(message.author)})"
    content = message.content or "Sem conteudo"
    attachment_urls = [att.url for att in message.attachments] if message.attachments else []
    embed = discord.Embed(
        title="Mensagem apagada",
        color=discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro:", value=author_text, inline=False)
    embed.add_field(name="Canal:", value=message.channel.mention, inline=False)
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
    if module_enabled(guild_config, "utilities"):
        await _maybe_add_insta_reactions(message, guild_config)
    if message.author.bot:
        return
    if await _handle_anti_spam(message, guild_config):
        return
    urls = URL_REGEX.findall(message.content or "")
    if message.attachments:
        urls.extend(att.url for att in message.attachments if att.url)
    if urls:
        channel_logs = await ensure_log_channel(message.guild, LOGS_URL, guild_config=guild_config)
        if channel_logs:
            unique_urls = []
            for url in urls:
                if url not in unique_urls:
                    unique_urls.append(url)
            embed = discord.Embed(
                title="URL detectada",
                color=discord.Color.blue(),
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="Membro:", value=f"{message.author.mention} ({user_tag(message.author)})", inline=False)
            embed.add_field(name="Canal:", value=message.channel.mention, inline=False)
            embed.add_field(name="URLs:", value=_truncate("\n".join(unique_urls), 1024), inline=False)
            embed.add_field(name="Mensagem:", value=_truncate(message.content or "Sem conteudo", 1024), inline=False)
            embed.add_field(name="Link:", value=message.jump_url, inline=False)
            await channel_logs.send(embed=embed)

    await bot.process_commands(message)
