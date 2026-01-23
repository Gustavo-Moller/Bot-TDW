import re

import discord

from app.bot_instance import bot
from app.discord_helpers import LOGS_MENSAGENS, LOGS_URL, ensure_log_channel
from app.events.message_helpers import (
    handle_anti_spam as _handle_anti_spam,
    maybe_add_insta_reactions as _maybe_add_insta_reactions,
    should_skip_delete_log,
)
from app.utils import user_tag
from app.xp.manager import award_message_xp
from db.repositories import get_guild_config
from utils.text import truncate_text
from utils.permissions import module_enabled

URL_REGEX = re.compile(r"https?://\S+", re.IGNORECASE)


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


def _build_urls(message: discord.Message) -> list[str]:
    urls = URL_REGEX.findall(message.content or "")
    if message.attachments:
        urls.extend(att.url for att in message.attachments if att.url)
    return urls


async def _get_message_log_channel(guild: discord.Guild, guild_config):
    return await ensure_log_channel(guild, LOGS_MENSAGENS, guild_config=guild_config)


async def _get_url_log_channel(guild: discord.Guild, guild_config):
    return await ensure_log_channel(guild, LOGS_URL, guild_config=guild_config)


async def _maybe_insta_reactions(message: discord.Message, guild_config) -> None:
    if module_enabled(guild_config, "utilities"):
        await _maybe_add_insta_reactions(message, guild_config)


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    if before.guild is None:
        return
    guild_config = await get_guild_config(before.guild.id)
    await _maybe_insta_reactions(after, guild_config)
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
    await _maybe_insta_reactions(message, guild_config)
    if message.author.bot:
        return
    if await _handle_anti_spam(message, guild_config):
        return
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
