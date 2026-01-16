import re

import discord

from app.bot_instance import bot
from app.discord_helpers import LOGS_MENSAGENS, LOGS_URL, ensure_log_channel
from app.utils import user_tag

URL_REGEX = re.compile(r"https?://\S+", re.IGNORECASE)


def _truncate(text: str, limit: int = 1000) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3]}..."


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message):
    if before.guild is None:
        return
    if before.author.bot:
        return
    if before.content == after.content:
        return
    channel_logs = await ensure_log_channel(before.guild, LOGS_MENSAGENS)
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
    if message.author and message.author.bot:
        return
    channel_logs = await ensure_log_channel(message.guild, LOGS_MENSAGENS)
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
    if message.author.bot:
        return
    urls = URL_REGEX.findall(message.content or "")
    if message.attachments:
        urls.extend(att.url for att in message.attachments if att.url)
    if urls:
        channel_logs = await ensure_log_channel(message.guild, LOGS_URL)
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
